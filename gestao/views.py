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

    paginator = Paginator(pedidos, 25)
    pagina = paginator.get_page(request.GET.get("page"))
    template = "gestao/listagem_pedidos.html"
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        template = "gestao/_conteudo_listagem.html"

    return render(
        request,
        template,
        {
            "pagina": pagina,
            "page_numbers": paginator.get_elided_page_range(pagina.number),
            "ellipsis": Paginator.ELLIPSIS,
            "status_filter": status_filter,
            "opcoes_status": opcoes_status,
            "total_pedidos": sum(contagens.values()),
        },
    )
