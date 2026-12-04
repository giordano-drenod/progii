from django.urls import path

from . import views

app_name = "gestao"

urlpatterns = [
    path("", views.listagem_pedidos, name="listagem"),
    path("estatisticas/", views.estatisticas_pedidos, name="estatisticas"),
    path("<uuid:protocolo>/editar/", views.editar_pedido_view, name="editar"),
    path("<uuid:protocolo>/excluir/", views.excluir_pedido_view, name="excluir"),
    path("<uuid:protocolo>/", views.detalhe_pedido, name="detalhe"),
    path(
        "<uuid:protocolo>/modelo/",
        views.baixar_modelo,
        name="baixar_modelo",
    ),
    path(
        "<uuid:protocolo>/anexos/<int:anexo_id>/",
        views.baixar_anexo,
        name="baixar_anexo",
    ),
]
