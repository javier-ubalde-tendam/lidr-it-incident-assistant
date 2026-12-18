"""Errores de dominio compartidos por los servicios."""


class TicketNotFound(LookupError):
    """El ticket indicado no existe."""


class AnalysisNotFound(LookupError):
    """El análisis indicado no existe."""

    def __init__(self, analysis_id: int) -> None:
        super().__init__(f"Análisis {analysis_id} inexistente")
        self.analysis_id = analysis_id
