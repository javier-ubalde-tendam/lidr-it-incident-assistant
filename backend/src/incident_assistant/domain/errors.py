"""Errores de dominio compartidos por los servicios."""


class TicketNotFound(LookupError):
    """El ticket indicado no existe."""
