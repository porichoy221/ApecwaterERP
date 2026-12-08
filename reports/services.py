"""Read-only report figures (Stage 9, D-27). No tables: everything is
worked out from the saved sales, returns, payments and expenses, so the
reports always agree with the ledger.

Definitions (BUSINESS_RULES.md section 8):
- Net sales = invoice totals (after item and invoice discounts).
- Returns = value of approved returns (counted when approved).
- Cost of goods sold = quantity x unit cost of items sold, minus the cost
  of items returned "back to stock" (damaged returns stay a cost).
- Gross profit = net sales - returns - cost of goods sold.
- Net profit = gross profit - expenses (not reversed, by expense date).
"""

from decimal import Decimal

from django.db.models import Count, DecimalField, ExpressionWrapper, F, Q, Sum
from django.db.models.functions import TruncDay, TruncMonth, TruncYear

from expenses.models import Expense
from sales.models import (
    RETURN_CREDIT, CustomerPayment, CustomerPaymentReversal, Sale, SaleItem, SaleReturn, SaleReturnItem,
)

ZERO = Decimal('0.00')
MONEY = DecimalField(max_digits=14, decimal_places=2)
TRUNC = {'day': TruncDay, 'month': TruncMonth, 'year': TruncYear}


def _periods(queryset, date_field, group, **sums):
    """{period date: {name: sum}} for the queryset grouped by period."""
    trunc = TRUNC[group](date_field)
    rows = queryset.annotate(period=trunc).values('period').annotate(**sums).order_by('period')
    return {row.pop('period').date(): row for row in rows}


def sales_report(*, branches, start, end, group='day', salesman=None):
    """One row per period with sales, returns, cost and gross profit, plus
    totals. `branches`: a Branch queryset. `salesman`: only that user's
    sales (and returns of them)."""
    sales = Sale.objects.filter(branch__in=branches, created_at__date__range=(start, end))
    items = SaleItem.objects.filter(sale__in=sales)
    returns = SaleReturn.objects.filter(branch__in=branches, status=SaleReturn.Status.APPROVED,
                                        decided_at__date__range=(start, end))
    if salesman is not None:
        sales, items = sales.filter(salesman=salesman), items.filter(sale__salesman=salesman)
        returns = returns.filter(sale__salesman=salesman)
    restocked = SaleReturnItem.objects.filter(sale_return__in=returns,
                                              condition=SaleReturnItem.Condition.RESTOCK)

    cost_of = ExpressionWrapper(F('quantity') * F('unit_cost'), output_field=MONEY)
    returned_cost_of = ExpressionWrapper(F('quantity') * F('sale_item__unit_cost'), output_field=MONEY)
    by_sale = _periods(sales, 'created_at', group, invoices=Count('pk'), gross=Sum('subtotal'),
                       line_disc=Sum('line_discount_total'), inv_disc=Sum('invoice_discount'), net=Sum('total'))
    by_cost = _periods(items, 'sale__created_at', group, cost=Sum(cost_of))
    by_return = _periods(returns, 'decided_at', group, returns=Sum('credit_total'))
    by_back = _periods(restocked, 'sale_return__decided_at', group, back=Sum(returned_cost_of))

    rows = []
    for period in sorted(set(by_sale) | set(by_return)):
        s, r = by_sale.get(period, {}), by_return.get(period, {})
        net = s.get('net') or ZERO
        returned = r.get('returns') or ZERO
        cost = ((by_cost.get(period, {}).get('cost') or ZERO)
                - (by_back.get(period, {}).get('back') or ZERO)).quantize(Decimal('0.01'))
        rows.append({
            'period': period, 'invoices': s.get('invoices') or 0, 'gross': s.get('gross') or ZERO,
            'discounts': (s.get('line_disc') or ZERO) + (s.get('inv_disc') or ZERO), 'net_sales': net,
            'returns': returned, 'cost': cost, 'gross_profit': net - returned - cost,
        })
    totals = {key: sum((row[key] for row in rows), ZERO if key != 'invoices' else 0)
              for key in ('invoices', 'gross', 'discounts', 'net_sales', 'returns', 'cost', 'gross_profit')}
    return {'rows': rows, 'totals': totals}


def money_received(*, branches, start, end, salesman=None):
    """Money received from customers by method (less payments reversed in
    the period), and refunds by method. Return credits are not money."""
    payments = CustomerPayment.objects.filter(branch__in=branches, created_at__date__range=(start, end)).exclude(
        method=RETURN_CREDIT)
    refunds = SaleReturn.objects.filter(branch__in=branches, status=SaleReturn.Status.APPROVED,
                                        decided_at__date__range=(start, end), refunded__gt=0)
    reversals = CustomerPaymentReversal.objects.filter(payment__branch__in=branches,
                                                       created_at__date__range=(start, end))
    if salesman is not None:
        payments = payments.filter(received_by=salesman)
        refunds = refunds.filter(sale__salesman=salesman)
        reversals = reversals.filter(payment__received_by=salesman)
    received = dict(payments.values_list('method').annotate(s=Sum('amount')).order_by())
    for method, amount in reversals.values_list('payment__method').annotate(s=Sum('payment__amount')).order_by():
        received[method] = received.get(method, ZERO) - amount
    refunded = dict(refunds.values_list('refund_method').annotate(s=Sum('refunded')).order_by())
    labels = dict(CustomerPayment._meta.get_field('method').choices)
    rows = [{'method': labels[m], 'received': received.get(m, ZERO), 'refunded': refunded.get(m, ZERO),
             'net': received.get(m, ZERO) - refunded.get(m, ZERO)}
            for m in labels if m != RETURN_CREDIT and (m in received or m in refunded)]
    return {'rows': rows, 'received': sum(received.values(), ZERO), 'refunded': sum(refunded.values(), ZERO)}


def expenses_by_category(*, branches, start, end, head_office=False):
    """Expenses not reversed, by expense date. `head_office`: include the
    Head Office expenses (no branch)."""
    expenses = Expense.objects.filter(spent_on__range=(start, end), reversal__isnull=True)
    if head_office:
        expenses = expenses.filter(Q(branch__in=branches) | Q(branch__isnull=True))
    else:
        expenses = expenses.filter(branch__in=branches)
    rows = list(expenses.values('category__name').annotate(total=Sum('amount')).order_by('category__name'))
    return {'rows': rows, 'total': sum((r['total'] for r in rows), ZERO)}


def profit_report(*, branches, start, end, head_office=False):
    sales = sales_report(branches=branches, start=start, end=end, group='day')['totals']
    expenses = expenses_by_category(branches=branches, start=start, end=end, head_office=head_office)
    return {'sales': sales, 'expenses': expenses, 'net_profit': sales['gross_profit'] - expenses['total']}
