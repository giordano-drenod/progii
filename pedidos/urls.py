from django.urls import path

from . import views

app_name = "pedidos"

urlpatterns = [
    path("", views.cadastrar, name="cadastro"),
    path("sucesso/", views.sucesso, name="sucesso"),
]
