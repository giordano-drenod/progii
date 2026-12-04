import logging
import os
from calendar import monthrange
from contextlib import contextmanager
from datetime import datetime, time, timedelta
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import EstadoLimpezaArmazenamento, Pedido, PedidoAnexo

logger = logging.getLogger(__name__)

MIB = 1024 * 1024
LIMIAR_LIMPEZA_MIB = 480
LIMITE_OPERACIONAL_MIB = 500
LIMITE_RIGIDO_MIB = 512
RESERVA_METADADOS = MIB
INTERVALO_VERIFICACAO = timedelta(minutes=15)
MENSAGEM_SEM_ESPACO = (
    "O espaço de armazenamento do projeto (banco de dados e arquivos) atingiu "
    "o limite. Entre em contato com a sala de impressão 3D do curso para enviar "
    "novos arquivos."
)


class ArmazenamentoSemEspaco(Exception):
    pass


def arquivos_novos_formulario(formulario):
    arquivos = []
    if "arquivo_stl" in formulario.changed_data:
        arquivo_stl = formulario.cleaned_data.get("arquivo_stl")
        if arquivo_stl:
            arquivos.append(arquivo_stl)
    arquivos.extend(formulario.cleaned_data.get("fotos", []))
    return arquivos


def _tamanho_arquivo(arquivo):
    blocos = getattr(arquivo, "st_blocks", None)
    if blocos is not None:
        return blocos * 512
    return arquivo.st_size


def tamanho_projeto():
    raiz = Path(settings.BASE_DIR)
    pastas = [raiz]
    tamanho = 0

    while pastas:
        pasta = pastas.pop()
        with os.scandir(pasta) as entradas:
            for entrada in entradas:
                try:
                    if entrada.is_dir(follow_symlinks=False):
                        if entrada.name != ".git":
                            pastas.append(Path(entrada.path))
                    elif entrada.is_file(follow_symlinks=False):
                        tamanho += _tamanho_arquivo(
                            entrada.stat(follow_symlinks=False)
                        )
                except FileNotFoundError:
                    continue

    return tamanho


def _proxima_meia_noite(agora):
    local = timezone.localtime(agora)
    amanha = local.date() + timedelta(days=1)
    return timezone.make_aware(
        datetime.combine(amanha, time.min),
        timezone.get_current_timezone(),
    )


def _inicio_mes(data):
    return data.replace(day=1)


def _ultima_meia_noite_sabado(ano, mes):
    ultimo_dia = monthrange(ano, mes)[1]
    data = datetime(ano, mes, ultimo_dia).date()
    dias_desde_sabado = (data.weekday() - 5) % 7
    ultimo_sabado = data - timedelta(days=dias_desde_sabado)
    return timezone.make_aware(
        datetime.combine(ultimo_sabado, time.min),
        timezone.get_current_timezone(),
    )


def _seis_meses_antes(agora):
    local = timezone.localtime(agora)
    mes_absoluto = local.year * 12 + local.month - 1 - 6
    ano, mes_indice = divmod(mes_absoluto, 12)
    mes = mes_indice + 1
    dia = min(local.day, monthrange(ano, mes)[1])
    return local.replace(year=ano, month=mes, day=dia)


def _estado_bloqueado(travar_escrita=False):
    EstadoLimpezaArmazenamento.objects.get_or_create(pk=1)
    estado = EstadoLimpezaArmazenamento.objects.select_for_update().get(pk=1)
    if travar_escrita:
        estado.save(update_fields=["limpeza_agendada_em"])
    return estado


def _limpar_arquivos_pedido(pedido):
    pedido = Pedido.objects.select_for_update().get(pk=pedido.pk)
    if pedido.status != Pedido.Status.CONCLUIDO:
        return False

    agora = timezone.now()
    houve_arquivo = False
    sucesso = True
    modelo_alterado = False
    alteracoes_anexos = []

    if pedido.arquivo_stl.name:
        houve_arquivo = True
        nome = pedido.arquivo_stl.name
        armazenamento = pedido.arquivo_stl.storage
        try:
            armazenamento.delete(nome)
        except OSError:
            logger.exception(
                "Falha ao remover STL do pedido concluído %s.",
                pedido.protocolo,
            )
            sucesso = False
        else:
            pedido.arquivo_stl = ""
            modelo_alterado = True

    for anexo in pedido.anexos.all():
        if not anexo.arquivo.name:
            continue
        houve_arquivo = True
        nome = anexo.arquivo.name
        armazenamento = anexo.arquivo.storage
        try:
            armazenamento.delete(nome)
        except OSError:
            logger.exception(
                "Falha ao remover foto do pedido concluído %s.",
                pedido.protocolo,
            )
            sucesso = False
        else:
            anexo.arquivo = ""
            alteracoes_anexos.append(anexo)

    if alteracoes_anexos:
        PedidoAnexo.objects.bulk_update(alteracoes_anexos, ["arquivo"])

    if houve_arquivo and sucesso:
        pedido.arquivos_removidos_em = agora
        modelo_alterado = True
    if modelo_alterado:
        campos = ["arquivo_stl"]
        if houve_arquivo and sucesso:
            campos.append("arquivos_removidos_em")
        pedido.save(update_fields=campos)

    return sucesso and houve_arquivo


def _pedidos_concluidos(cutoff=None):
    pedidos = (
        Pedido.objects.filter(status=Pedido.Status.CONCLUIDO)
        .prefetch_related("anexos")
        .order_by("enviado_em", "pk")
    )
    if cutoff is not None:
        pedidos = pedidos.filter(enviado_em__lt=cutoff)
    return pedidos


def _limpar_arquivos_antigos(cutoff=None, tamanho_alvo=None, tamanho_atual=None):
    sucesso = True
    tamanho_atual = tamanho_projeto() if tamanho_atual is None else tamanho_atual
    if tamanho_alvo is not None and tamanho_atual <= tamanho_alvo:
        return tamanho_atual, sucesso

    for pedido in _pedidos_concluidos(cutoff):
        tem_arquivos = bool(pedido.arquivo_stl.name) or any(
            anexo.arquivo.name for anexo in pedido.anexos.all()
        )
        if not tem_arquivos:
            continue

        try:
            arquivo_removido = _limpar_arquivos_pedido(pedido)
        except OSError:
            logger.exception(
                "Falha ao liberar arquivos do pedido concluído %s.",
                pedido.protocolo,
            )
            sucesso = False
            continue

        if not arquivo_removido:
            sucesso = False
        tamanho_atual = tamanho_projeto()
        if tamanho_alvo is not None and tamanho_atual <= tamanho_alvo:
            break

    return tamanho_atual, sucesso


def _limpeza_mensal_vencida(estado, agora_local):
    primeiro_dia = _inicio_mes(agora_local.date())
    horario = _ultima_meia_noite_sabado(primeiro_dia.year, primeiro_dia.month)
    return (
        agora_local >= timezone.localtime(horario)
        and estado.ultima_limpeza_mensal != primeiro_dia
    )


def _executar_limpeza_agendada(estado, agora, tamanho_atual):
    agora_local = timezone.localtime(agora)
    limpeza_mensal = _limpeza_mensal_vencida(estado, agora_local)
    limpeza_cota = (
        estado.limpeza_agendada_em is not None
        and estado.limpeza_agendada_em <= agora
    )

    if limpeza_mensal:
        tamanho_atual, sucesso = _limpar_arquivos_antigos(
            cutoff=_seis_meses_antes(agora),
            tamanho_atual=tamanho_atual,
        )
        if sucesso:
            estado.ultima_limpeza_mensal = _inicio_mes(agora_local.date())
        else:
            estado.limpeza_agendada_em = agora + INTERVALO_VERIFICACAO

    if limpeza_cota or (
        limpeza_mensal and tamanho_atual > LIMIAR_LIMPEZA_MIB * MIB
    ):
        tamanho_atual, sucesso_cota = _limpar_arquivos_antigos(
            tamanho_alvo=LIMIAR_LIMPEZA_MIB * MIB,
            tamanho_atual=tamanho_atual,
        )
        if not sucesso_cota:
            estado.limpeza_agendada_em = agora + INTERVALO_VERIFICACAO

    if tamanho_atual <= LIMIAR_LIMPEZA_MIB * MIB:
        estado.limpeza_agendada_em = None
    elif tamanho_atual >= LIMITE_RIGIDO_MIB * MIB:
        estado.limpeza_agendada_em = agora + INTERVALO_VERIFICACAO
    elif (
        estado.limpeza_agendada_em is None
        or estado.limpeza_agendada_em <= agora
    ):
        estado.limpeza_agendada_em = _proxima_meia_noite(agora)

    return tamanho_atual


def verificar_limpeza_armazenamento():
    agora = timezone.now()
    with transaction.atomic():
        estado = _estado_bloqueado()
        vencida = (
            estado.limpeza_agendada_em is not None
            and estado.limpeza_agendada_em <= agora
        )
        mensal = _limpeza_mensal_vencida(
            estado,
            timezone.localtime(agora),
        )
        verificar_tamanho = (
            estado.ultima_verificacao_em is None
            or agora - estado.ultima_verificacao_em >= INTERVALO_VERIFICACAO
        )
        if not (vencida or mensal or verificar_tamanho):
            return

        if vencida or mensal:
            estado.save(update_fields=["limpeza_agendada_em"])

        tamanho_atual = tamanho_projeto()
        if tamanho_atual >= LIMITE_RIGIDO_MIB * MIB:
            estado.limpeza_agendada_em = agora
        if (
            tamanho_atual > LIMIAR_LIMPEZA_MIB * MIB
            and estado.limpeza_agendada_em is None
        ):
            local = timezone.localtime(agora)
            estado.limpeza_agendada_em = (
                agora
                if local.hour < 6
                else _proxima_meia_noite(agora)
            )

        if vencida or mensal or (
            estado.limpeza_agendada_em is not None
            and estado.limpeza_agendada_em <= agora
        ):
            tamanho_atual = _executar_limpeza_agendada(
                estado,
                agora,
                tamanho_atual,
            )

        if tamanho_atual > LIMIAR_LIMPEZA_MIB * MIB:
            logger.warning(
                "Armazenamento do projeto acima de %s MiB (%s bytes).",
                LIMIAR_LIMPEZA_MIB,
                tamanho_atual,
            )
        if tamanho_atual >= LIMITE_RIGIDO_MIB * MIB:
            logger.error(
                "A pasta do projeto continua no limite rígido após a limpeza (%s bytes).",
                tamanho_atual,
            )

        estado.ultima_verificacao_em = agora
        estado.save(
            update_fields=[
                "limpeza_agendada_em",
                "ultima_limpeza_mensal",
                "ultima_verificacao_em",
            ]
        )


@contextmanager
def reservar_espaco_para_upload(arquivos):
    tamanho_novo = sum(arquivo.size for arquivo in arquivos)
    reserva = tamanho_novo + RESERVA_METADADOS
    limite_operacional = LIMITE_OPERACIONAL_MIB * MIB

    with transaction.atomic():
        estado = _estado_bloqueado(travar_escrita=True)
        tamanho_atual = tamanho_projeto()

        if tamanho_atual + reserva > limite_operacional:
            tamanho_alvo = limite_operacional - reserva
            if tamanho_alvo < 0:
                raise ArmazenamentoSemEspaco(MENSAGEM_SEM_ESPACO)
            tamanho_atual, _ = _limpar_arquivos_antigos(
                tamanho_alvo=tamanho_alvo,
                tamanho_atual=tamanho_atual,
            )

        if tamanho_atual + reserva > limite_operacional:
            raise ArmazenamentoSemEspaco(MENSAGEM_SEM_ESPACO)

        yield

        tamanho_final = tamanho_projeto()
        if tamanho_final >= LIMITE_RIGIDO_MIB * MIB:
            logger.critical(
                "O tamanho da pasta do projeto atingiu o limite rígido após um envio (%s bytes).",
                tamanho_final,
            )
        if tamanho_final > LIMIAR_LIMPEZA_MIB * MIB:
            estado.limpeza_agendada_em = _proxima_meia_noite(timezone.now())
        estado.ultima_verificacao_em = timezone.now()
        estado.save(
            update_fields=["limpeza_agendada_em", "ultima_verificacao_em"]
        )
