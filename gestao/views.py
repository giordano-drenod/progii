from django.contrib.admin.views.decorators import staff_member_required
from django.core.paginator import Paginator
from django.db.models import Count
from django.shortcuts import render

from pedidos.models import Pedido


@staff_member_required
def listagem_pedidos(request):
    status_filter = request.GET.get("status", "")
    status_validos = {valor for valor, _ in Pedido.Status.choices}
    if status_filter not in status_validos:
        status_filter = ""

    contagens = dict(
        Pedido.objects.values("status")
        .annotate(total=Count("pk"))
        .values_list("status", "total")
    )
    opcoes_status = [
        {
            "valor": valor,
            "rotulo": rotulo,
            "quantidade": contagens.get(valor, 0),
        }
        for valor, rotulo in Pedido.Status.choices
    ]

    pedidos = Pedido.objects.all()
    if status_filter:
        pedidos = pedidos.filter(status=status_filter)

    pagina = Paginator(pedidos, 25).get_page(request.GET.get("page"))
    return render(
        request,
        "gestao/listagem_pedidos.html",
        {
            "pagina": pagina,
            "status_filter": status_filter,
            "opcoes_status": opcoes_status,
            "total_pedidos": sum(contagens.values()),
        },
    )
