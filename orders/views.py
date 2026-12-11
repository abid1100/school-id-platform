from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from portal.access import require_role
from schooldesk.models import Child
from .models import CashReceipt, IDOrder


def linked_children(request):
    return Child.objects.filter(parent=request.user, section__school=request.membership.school)


@require_role('parent')
@require_GET
def parent(request):
    children = linked_children(request)
    history = IDOrder.objects.filter(child__in=children, school=request.membership.school).select_related('child', 'receipt').order_by('-opened_at')
    return render(request, 'orders/parent.html', {'available': children.filter(id_order__isnull=True), 'history': history})


@require_role('parent')
@require_POST
def open_order(request, child_id):
    child = get_object_or_404(linked_children(request), pk=child_id)
    IDOrder.objects.get_or_create(child=child, defaults={'school': request.membership.school})
    return redirect('orders:parent')


def school_orders(request):
    return IDOrder.objects.filter(school=request.membership.school, child__section__school=request.membership.school)


@require_role('vp')
@require_GET
def vp(request):
    orders = school_orders(request).select_related('child', 'receipt').order_by('-opened_at')
    return render(request, 'orders/vp.html', {'orders': orders})


@require_role('vp')
@require_POST
def issue(request, order_id):
    order = get_object_or_404(school_orders(request), pk=order_id)
    CashReceipt.objects.get_or_create(order=order, defaults={'issued_by': request.user})
    return redirect('orders:vp')


@require_role('finance')
@require_GET
def finance(request):
    # Ledger follows the school of issue, not a child's current class or school.
    entries = CashReceipt.objects.filter(order__school=request.membership.school).order_by('-issued_at').values(
        'id', 'order_id', 'order__price_inr', 'issued_at')
    return render(request, 'orders/finance.html', {'entries': entries})

