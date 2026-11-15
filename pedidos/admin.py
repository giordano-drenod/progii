from django.contrib import admin

from .models import HistoricoPedido, Pedido, PedidoAnexo


@admin.register(Pedido)
class PedidoAdmin(admin.ModelAdmin):
    list_display = ("protocolo", "matricula", "disciplina", "status", "enviado_em")
    list_filter = ("status", "disciplina", "enviado_em")
    search_fields = ("protocolo", "matricula", "email", "nome_arquivo_original")
    readonly_fields = (
        "protocolo",
        "matricula",
        "email",
        "telefone",
        "arquivo_stl",
        "nome_arquivo_original",
        "quantidade",
        "dimensao_x",
        "dimensao_y",
        "dimensao_z",
        "unidade",
        "disciplina",
        "descricao",
        "cor_preferida",
        "link_video",
        "status",
        "codigo_autorizacao_hash",
        "enviado_em",
        "atualizado_em",
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PedidoAnexo)
class PedidoAnexoAdmin(admin.ModelAdmin):
    list_display = ("pedido", "enviado_em")
    readonly_fields = ("pedido", "arquivo", "enviado_em")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(HistoricoPedido)
class HistoricoPedidoAdmin(admin.ModelAdmin):
    list_display = ("pedido", "status_anterior", "novo_status", "alterado_em")
    readonly_fields = (
        "pedido",
        "status_anterior",
        "novo_status",
        "observacao",
        "administrador",
        "alterado_em",
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
