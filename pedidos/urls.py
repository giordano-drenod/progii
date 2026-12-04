from django.urls import path

from . import views

app_name = "pedidos"

urlpatterns = [
    path("", views.cadastrar, name="cadastro"),
    path("sucesso/", views.sucesso, name="sucesso"),
    path("status/", views.verificar_status_pedido, name="verificar_status"),
    path("editar/", views.autorizar_edicao, name="autorizar_edicao"),
    path(
        "editar/<uuid:protocolo>/",
        views.editar_solicitacao,
        name="editar",
    ),
]
