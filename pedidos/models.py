import re
import struct
import uuid
from pathlib import PurePath

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models.fields.files import FieldFile


MAX_TAMANHO_STL = 25 * 1024 * 1024
MAX_TAMANHO_FOTO = 5 * 1024 * 1024


def validar_arquivo_stl(arquivo):
    if PurePath(arquivo.name).suffix.lower() != ".stl":
        raise ValidationError("Envie um arquivo com extensão .stl.")
    if arquivo.size > MAX_TAMANHO_STL:
        raise ValidationError("O arquivo STL deve ter no máximo 25 MB.")
    if arquivo.size < 84:
        raise ValidationError("O arquivo não contém um modelo STL válido.")

    arquivo_armazenado = isinstance(arquivo, FieldFile)
    ja_estava_aberto = arquivo_armazenado and arquivo._file is not None
    try:
        arquivo.seek(0)
        conteudo = arquivo.read()
    finally:
        if arquivo_armazenado and not ja_estava_aberto:
            if arquivo._file is not None:
                arquivo.close()
        else:
            arquivo.seek(0)

    if len(conteudo) >= 84:
        quantidade_triangulos = struct.unpack("<I", conteudo[80:84])[0]
        if quantidade_triangulos and 84 + quantidade_triangulos * 50 == len(conteudo):
            return

    try:
        linhas = [
            linha.strip()
            for linha in conteudo.decode("ascii").splitlines()
            if linha.strip()
        ]
    except UnicodeDecodeError as erro:
        raise ValidationError("O conteúdo do arquivo não é um STL válido.") from erro

    if (
        len(linhas) < 9
        or not (linhas[0] == "solid" or linhas[0].lower().startswith("solid "))
        or not (
            linhas[-1] == "endsolid"
            or linhas[-1].lower().startswith("endsolid ")
        )
    ):
        raise ValidationError("O conteúdo do arquivo não é um STL válido.")

    corpo = linhas[1:-1]
    padrao_numero = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
    padrao_normal = re.compile(
        rf"facet\s+normal\s+{padrao_numero}\s+{padrao_numero}\s+{padrao_numero}",
        re.IGNORECASE,
    )
    padrao_vertice = re.compile(
        rf"vertex\s+{padrao_numero}\s+{padrao_numero}\s+{padrao_numero}",
        re.IGNORECASE,
    )

    if not corpo or len(corpo) % 7:
        raise ValidationError("O conteúdo do arquivo não é um STL válido.")

    for indice in range(0, len(corpo), 7):
        triangulo = corpo[indice : indice + 7]
        if (
            not padrao_normal.fullmatch(triangulo[0])
            or triangulo[1].lower() != "outer loop"
            or not all(padrao_vertice.fullmatch(linha) for linha in triangulo[2:5])
            or triangulo[5].lower() != "endloop"
            or triangulo[6].lower() != "endfacet"
        ):
            raise ValidationError("O conteúdo do arquivo não é um STL válido.")


def validar_foto(arquivo):
    extensao = PurePath(arquivo.name).suffix.lower()
    if extensao not in {".jpg", ".jpeg", ".png", ".webp"}:
        raise ValidationError("As fotos devem estar nos formatos JPG, PNG ou WEBP.")
    if arquivo.size > MAX_TAMANHO_FOTO:
        raise ValidationError("Cada foto deve ter no máximo 5 MB.")

    arquivo.seek(0)
    cabecalho = arquivo.read(12)
    arquivo.seek(0)

    valido = (
        (extensao in {".jpg", ".jpeg"} and cabecalho.startswith(b"\xff\xd8\xff"))
        or (extensao == ".png" and cabecalho.startswith(b"\x89PNG\r\n\x1a\n"))
        or (
            extensao == ".webp"
            and cabecalho[:4] == b"RIFF"
            and cabecalho[8:12] == b"WEBP"
        )
    )
    if not valido:
        raise ValidationError("O conteúdo da foto não corresponde ao formato informado.")


def caminho_arquivo_stl(instancia, nome_arquivo):
    return f"pedidos/{instancia.protocolo.hex}/modelo.stl"


def caminho_anexo(instancia, nome_arquivo):
    extensao = PurePath(nome_arquivo).suffix.lower()
    return f"pedidos/{instancia.pedido.protocolo.hex}/anexos/{uuid.uuid4().hex}{extensao}"


class Pedido(models.Model):
    class Status(models.TextChoices):
        AGUARDANDO = "aguardando", "Aguardando"
        EM_EXECUCAO = "em_execucao", "Em execução"
        CONCLUIDO = "concluido", "Concluído"
        PROBLEMA = "problema", "Problema"

    protocolo = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    matricula = models.CharField(max_length=30)
    email = models.EmailField()
    telefone = models.CharField(max_length=30, blank=True)
    arquivo_stl = models.FileField(
        upload_to=caminho_arquivo_stl,
        validators=[validar_arquivo_stl],
        blank=True,
    )
    nome_arquivo_original = models.CharField(max_length=255)
    quantidade = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    dimensao_x = models.DecimalField(
        max_digits=12, decimal_places=2, blank=True, null=True,
        validators=[MinValueValidator(0.01)],
    )
    dimensao_y = models.DecimalField(
        max_digits=12, decimal_places=2, blank=True, null=True,
        validators=[MinValueValidator(0.01)],
    )
    dimensao_z = models.DecimalField(
        max_digits=12, decimal_places=2, blank=True, null=True,
        validators=[MinValueValidator(0.01)],
    )
    disciplina = models.CharField(max_length=120)
    descricao = models.TextField(max_length=2000)
    cor_preferida = models.CharField(max_length=60, blank=True)
    link_video = models.URLField(max_length=500, blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.AGUARDANDO
    )
    codigo_autorizacao_hash = models.CharField(max_length=128)
    codigo_autorizacao_indice = models.CharField(
        max_length=64, unique=True, null=True, blank=True
    )
    enviado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)
    arquivos_removidos_em = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ["-enviado_em"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantidade__gte=1),
                name="pedido_quantidade_positiva",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(dimensao_x__isnull=False)
                    | models.Q(dimensao_y__isnull=False)
                    | models.Q(dimensao_z__isnull=False)
                ),
                name="pedido_ao_menos_uma_dimensao",
                violation_error_message="Informe pelo menos uma dimensão da peça.",
            ),
            models.CheckConstraint(
                condition=(
                    (models.Q(dimensao_x__isnull=True) | models.Q(dimensao_x__gt=0))
                    & (models.Q(dimensao_y__isnull=True) | models.Q(dimensao_y__gt=0))
                    & (models.Q(dimensao_z__isnull=True) | models.Q(dimensao_z__gt=0))
                ),
                name="pedido_dimensoes_positivas",
            ),
        ]

    def __str__(self):
        return str(self.protocolo)


class PedidoAnexo(models.Model):
    pedido = models.ForeignKey(
        Pedido, related_name="anexos", on_delete=models.CASCADE
    )
    arquivo = models.FileField(
        upload_to=caminho_anexo,
        validators=[validar_foto],
        blank=True,
    )
    enviado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["enviado_em"]

    def __str__(self):
        return f"Foto do pedido {self.pedido.protocolo}"


class HistoricoPedido(models.Model):
    pedido = models.ForeignKey(
        Pedido, related_name="historico", on_delete=models.CASCADE
    )
    status_anterior = models.CharField(
        max_length=20, choices=Pedido.Status.choices, blank=True
    )
    novo_status = models.CharField(max_length=20, choices=Pedido.Status.choices)
    observacao = models.TextField(blank=True)
    administrador = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="historicos_pedidos",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
    )
    alterado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["alterado_em"]

    def __str__(self):
        return f"{self.pedido.protocolo}: {self.get_novo_status_display()}"


class EstadoLimpezaArmazenamento(models.Model):
    ultima_limpeza_mensal = models.DateField(blank=True, null=True)
    limpeza_agendada_em = models.DateTimeField(blank=True, null=True)
    ultima_verificacao_em = models.DateTimeField(blank=True, null=True)
