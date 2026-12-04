import logging

from .storage import verificar_limpeza_armazenamento

logger = logging.getLogger(__name__)


class ManutencaoArmazenamentoMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        try:
            verificar_limpeza_armazenamento()
        except OSError:
            logger.exception(
                "Não foi possível verificar ou limpar o armazenamento do projeto."
            )
        return self.get_response(request)
