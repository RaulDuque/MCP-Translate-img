"""Hierarquia de erros controlados do projeto.

Cada erro carrega um ``exit_code`` usado pela CLI, para que falhas previsíveis
nunca terminem em traceback para o usuário final.
"""

from __future__ import annotations


class TranslateImgError(Exception):
    """Erro base de MCP Translate IMG."""

    exit_code: int = 1


class ConfigError(TranslateImgError):
    """Configuração inválida (variáveis de ambiente, provedores, limites)."""

    exit_code = 2


class StyleProfileError(ConfigError):
    """Perfil de estilo ausente, malformado ou incompatível com o idioma."""


class InputValidationError(TranslateImgError):
    """Entrada ou saída rejeitada pela validação (caminho, formato, segurança)."""

    exit_code = 2


class NotImplementedStageError(TranslateImgError):
    """Etapa do pipeline que ainda não foi implementada nesta versão.

    Usado em vez de produzir resultados falsos: a chamada falha de forma
    explícita e informa a fase do roadmap em que a etapa está prevista.
    """

    exit_code = 3

    def __init__(self, stage: str, planned_phase: int) -> None:
        self.stage = stage
        self.planned_phase = planned_phase
        super().__init__(
            f"etapa '{stage}' ainda não implementada (prevista para a Fase {planned_phase} "
            "do roadmap); nenhum arquivo foi gerado ou alterado"
        )


class OcrUnavailableError(TranslateImgError):
    """Dependências do OCR ausentes ou modelos não preparados.

    Corrija com ``pip install -e ".[ocr]"`` e ``translate-img models prepare``.
    """

    exit_code = 5


class AnalysisOutputExistsError(InputValidationError):
    """A pasta de saída já contém um resultado; use ``--overwrite`` para substituí-lo."""


class OutputSafetyError(InputValidationError):
    """Operação de saída recusada por segurança (link, junction, arquivo alheio).

    Levantada antes de qualquer alteração na pasta de saída.
    """


class OutputRecoveryError(InputValidationError):
    """Uma troca interrompida não pôde ser resolvida com segurança.

    Os dados anteriores foram preservados na pasta de backup indicada; é
    necessária conferência manual antes de novas análises nessa saída.
    """


class OutputLockedError(InputValidationError):
    """Outra execução está usando a mesma pasta de saída."""


class AnalysisFailedError(TranslateImgError):
    """Nenhuma página foi analisada; o resultado anterior foi preservado."""

    exit_code = 4


class TranslationUnavailableError(TranslateImgError):
    """Dependências de tradução ausentes ou pacotes de tradução não preparados.

    Corrija com ``pip install -e ".[translate]"`` e ``translate-img mt-models prepare``.
    """

    exit_code = 6


class LanguagePairUnavailableError(TranslationUnavailableError):
    """Não há rota de tradução (direta ou via inglês) para o par pedido."""


class TranslationInputError(InputValidationError):
    """Entrada de tradução inválida (``analysis.json``, glossário, revisão ou projeto)."""
