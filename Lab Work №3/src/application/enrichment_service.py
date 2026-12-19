"""Сервис обогащения данных инцидентов через подключенный порт LLM."""
from typing import Callable, Optional
from src.domain.entities import CustomFieldSpec, Ticket
from src.domain.ports import ILLMClient
from src.domain.results import ExtractionResult, ResultStatus, validate_value


class EnrichmentService:
    """Оркестратор батчевого извлечения кастомных признаков из тикетов."""

    def __init__(self, llm_client: ILLMClient):
        self.llm_client = llm_client

    def enrich_tickets(
        self,
        tickets: list[Ticket],
        spec: CustomFieldSpec,
        model_name: Optional[str] = None,
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
    ) -> list[Ticket]:
        """
        Последовательно/пакетно обогащает каждый тикет новым полем.
        Поддерживает progress_callback(current, total, status_message).
        """
        total = len(tickets)
        enriched_count = 0
        counts: dict[str, int] = {}

        for idx, ticket in enumerate(tickets):
            if progress_callback:
                progress_callback(idx, total, f"Обработка тикета {ticket.ticket_id} ({idx + 1}/{total})...")

            # Проверяем достаточность данных: обязательно тема + (описание или диалог)
            if not ticket.has_sufficient_content():
                result = ExtractionResult(status=ResultStatus.INSUFFICIENT_CONTENT, model=model_name)
            else:
                try:
                    raw = self.llm_client.extract_field(ticket=ticket, spec=spec, model_name=model_name)
                    result = raw if isinstance(raw, ExtractionResult) else ExtractionResult(
                        value=validate_value(raw, spec.field_type.value),
                        status=ResultStatus.SUCCESS if raw is not None else ResultStatus.UNKNOWN, model=model_name)
                    value = validate_value(result.value, spec.field_type.value)
                    if result.status in (ResultStatus.ERROR, ResultStatus.INSUFFICIENT_CONTENT, ResultStatus.UNKNOWN):
                        value = None
                    if result.status == ResultStatus.SUCCESS and value is None:
                        result.status = ResultStatus.UNKNOWN
                    result.value = value
                except Exception as exc:
                    result = ExtractionResult(status=ResultStatus.ERROR, error=str(exc), model=model_name)

            ticket.enriched_fields[spec.name] = result.value
            ticket.enrichment_results[spec.name] = result
            ticket.metadata["enrichment_skipped"] = result.status == ResultStatus.INSUFFICIENT_CONTENT
            ticket.verified = False
            counts[result.status.value] = counts.get(result.status.value, 0) + 1
            enriched_count += result.status == ResultStatus.SUCCESS

        if progress_callback:
            msg = f"Обработка завершена. Достоверных значений: {enriched_count}; статусы: {counts}"
            progress_callback(total, total, msg)

        return tickets
