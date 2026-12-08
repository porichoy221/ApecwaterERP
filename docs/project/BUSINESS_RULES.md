# Business Rules

All rules below are **PLANNED** except section 10 (IMPLEMENTED, Stage 1), section 2 rules 1-5 (IMPLEMENTED, Stage 2: `inventory.services`, tested) and section 7 (IMPLEMENTED, Stage 3: `purchasing.services`, tested) section 3 (IMPLEMENTED, Stage 4: `transfers.services`, tested), and sections 4 (except reversals; the receipt is Stage 6) and 5 (IMPLEMENTED, Stage 5: `sales.services`, tested). Each is tagged:
**[C]** = confirmed requirement. **[P]** = my proposed default, **PENDING CONFIRMATION** by the client.
Build these rules in `services.py` files (see `CODING_STANDARDS.md`) and cover each with a test.

## 1. Money and numbers
- **[P]** Store money as `DecimalField(max_digits=12, decimal_places=2)`. Never `float`, which causes rounding errors.
- **[P]** Currency is BDT (taka). Display format with Bangladeshi grouping (1,25,000) is a display concern only.
- **[P]** Every record stores the date-time with timezone (Django `USE_TZ` on; zone `Asia/Dhaka`).

## 2. Branch and stock
1. **[C]** Stock is kept per branch and product. A sale at branch A only reduces branch A's stock.
2. **[C]** Stock never changes silently: every change is a *stock movement* record with a type and reason.
3. **[C]** Stock cannot go below zero. A sale or transfer-out that would do so is rejected.
4. **[C]** Manual stock adjustment requires a written reason and an authorised user.
5. **[C]** Opening stock is entered once per branch and product as a movement of type "opening".

## 3. Stock transfer
```mermaid
stateDiagram-v2
    [*] --> Pending: Sender creates transfer
    Pending --> Received: Receiving branch confirms
    Pending --> Rejected: Receiver rejects / sender cancels
    Received --> [*]
    Rejected --> [*]
```
- **[C]** A transfer is not a sale: no income, no receipt, no customer.
- **[C]** Receiving branch must confirm before the goods enter its *available* stock.
- **[C]** When the sender creates the transfer, the sender's stock goes down immediately and the goods are "in transit" (neither lost nor sellable). On rejection or cancellation they return to the sender. (Proposed, accepted by the owner 2026-12-08.)
- **[C]** Owner, Manager and **Salesman** may send, receive, reject and cancel, at their own branches (Owner: any). Receive and reject belong to the receiving branch; cancel to the sending branch. Accountants only view (owner, 2026-12-08).
- **[C]** The status can be changed later (owner, 2026-12-08, D-33). A received, rejected or cancelled transfer can be put back "in transit", and then decided again, by an Owner or a Manager of the branch that holds the goods, with a reason. The stock moves back first, which is refused if the goods are gone. Every change is kept in the transfer's history and the audit log.
- **[C]** Reject and cancel need a reason. A transfer is decided once (the row is locked, so receive and cancel at the same moment cannot both succeed).
- **[P]** Receiving is all or nothing; a broken or missing item is then fixed with a stock adjustment (with reason).
- **[P]** Everyone sees the transfers of their own branches (sent or received).

## 4. Sale
```mermaid
flowchart TD
    A[Salesman picks branch customer and items] --> B{Stock enough at this branch?}
    B -- no --> X[Reject the sale]
    B -- yes --> C[Apply discounts and compute total]
    C --> D[Record payments, one or more methods]
    D --> E[Unpaid part becomes customer due at this branch]
    E --> F[Save sale: invoice number, stock out, ledger lines]
    F --> G[Customer receipt: click Print]
    G --> H{Office needs a copy?}
    H -- yes --> J[Office copy: click Print]
    H -- no --> I[Done]
```
1. **[C]** A sale records branch, salesman, customer, items, quantities, prices, discounts.
2. **[C]** Stock is validated before saving. Saving and stock deduction happen in **one database transaction**: both succeed or neither does.
3. **[C]** Invoice numbers are unique. Format: `<branch code>-<6-digit running number>` per branch, for example `HB-000142` (IMPLEMENTED; a locked counter row per branch).
4. **[C]** Receipts never block saving. Two copies: the **customer copy** (money receipt) is needed and the **office copy** is optional. Each prints only when someone clicks its Print button; nothing prints automatically (owner, 2026-12-08; IMPLEMENTED, Stage 6, D-24). Money received later for an old due gets its own receipt in the same way.
5. **[C]** A saved sale cannot be edited or cancelled by a salesman. Corrections use a *reversal* (section 9).
6. **[C]** The unit cost of each item at the time of sale is copied onto the sale line, so later price changes never alter old profit. Cost = the **latest purchase price** of the product (owner, 2026-12-08; D-21); reference buying price if never purchased.
7. **[C]** Prices include VAT; no separate VAT line (owner, 2026-12-08).
8. **[C]** Discounts on items and on the whole invoice, each a percentage or a fixed amount (D-22). The minimum price is checked after the item discount, and again on the total after the invoice discount.
9. **[C]** A walk-in sale (no customer) must be paid in full. Discounts have no limit by role; the minimum price is the only limit. One customer per phone number.

### Minimum price and free items (confirmed 2026-12-08, built in Stage 5)
- **[C]** A sale line may not be priced below the product's minimum price (`Product.min_price`, D-18).
- **[C]** Free item: any salesman may give an item free. The line keeps the normal price and gets a discount equal to it, so the line total is 0. Stock goes down as for any sale; the receipt shows the price, the discount, and "Free". No reason is required and there is no separate report. This is the one exception to the minimum-price rule (D-20).
- **[P]** The free item's cost still counts in cost of goods sold, so profit reports show what free items cost.

## 5. Payments and the customer ledger
- **[C]** Methods: Cash, bKash, Nagad, Rocket, Bank, Card. One sale can use several methods.
- **[C]** Each branch keeps its own balance for a customer; the customer record itself is shared.
- **[C]** Old dues can only be paid at the branch where the due exists.
- **[C]** Balance = sum of ledger lines for (customer, branch). Sale = **+amount** (customer owes more). Payment or advance = **-amount**. Positive means **due**, negative means **advance**.

Worked example (customer X at branch A):
| Event | Ledger line | Balance after |
|---|---|---|
| Existing due | +5,000 | 5,000 due |
| New purchase | +3,000 | 8,000 due |
| Customer pays | -2,000 | 6,000 due |
| Advance payment | -10,000 | 4,000 advance |

- **[C]** One payment can be allocated across several invoices. **[P]** Built: oldest invoice first, at the payment's own branch only. A payment taken with a sale pays that sale first, then old dues, then becomes an advance.
- **[C]** An advance is applied automatically to the next purchase.
- **[C]** Ledger lines are never edited or deleted; mistakes are reversed with a new line.

## 6. Returns and exchanges
IMPLEMENTED (Stage 7, `sales.services.create_return()`, tested; owner answers 2026-12-08, D-25).
- **[C]** Returned goods go back into stock automatically (a stock movement of type "return"). An item marked **damaged** is recorded on the return but not added to stock.
- **[C]** A return references the original sale and is taken only at that sale's branch. Returned quantity (approved plus waiting) cannot exceed the quantity sold. No time limit.
- **[C]** A returned item is worth what the customer paid for it: its line total minus its share of the invoice discount. A free item is worth 0. When the last of a line comes back it gets exactly what is left, so returns never give back more than was paid.
- **[C]** The value first lowers the amount still due on that invoice (a negative "return" ledger line). The rest is, as the salesman chooses, **given back** (by a payment method) or **kept as credit**: credit pays the customer's other dues at that branch (oldest first) and then stays as an advance. A walk-in sale's credit needs a customer to hold it.
- **[C]** Owner and Manager returns take effect at once. A **salesman's return waits** for an Owner or Manager of that branch to approve it (or reject it with a reason); stock and money change only on approval.
- **[C]** In an exchange, if the replacement costs more, the customer pays the difference. **Built as:** a return kept as credit, then a normal new sale, which uses the credit automatically. Since D-32 the return page has an "Exchange" choice: after saving, the new-sale page opens for the same customer and branch, and the customer pays only the difference.

## 7. Purchases and suppliers
- **[C]** A purchase increases the buying branch's stock and creates a supplier payable.
- **[C]** Supplier payments may be partial; the supplier's outstanding balance is the sum of purchases minus payments.
- **[C]** The balance is **company-wide**: one amount per supplier, which any branch may pay (owner, 2026-12-08; D-19). Each purchase and payment still records its branch (stock goes to that branch; the money leaves that branch's cash).
- **[C]** A purchase, its items, the stock increase and the ledger line are saved in one transaction. Each line keeps its own unit cost.
- **[P]** Paying more than is owed is refused (no supplier advance yet).
- **[C]** Corrections are reversals with a reason, by the Owner or a Manager of that branch. Reversing a purchase takes its stock back out; refused if the goods are no longer in stock. Reversing a paid purchase can leave a negative balance (the supplier owes us).

## 8. Expenses, profit, cash closing
- **[C]** Expense fields: amount, category, date, branch (or Head Office), payment method, description.
- **[C]** Gross profit = net sales (after discounts) - returns - cost of goods sold. Cost of goods sold = quantity x the unit cost saved on each sale line (latest purchase price, D-21), minus the cost of items returned back to stock; damaged returns stay a cost. IMPLEMENTED (Stage 9, `reports.services`, D-27).
- **[C]** Net profit = gross profit - expenses in the period (by expense date, reversed ones left out). IMPLEMENTED (Stage 9).
- **[C]** Expenses are for a branch or the Head Office (no branch). They count at once, whoever enters them (owner, 2026-12-08: no approval). A mistake is reversed by an Owner or Manager with a reason. IMPLEMENTED (Stage 8).
- **[C]** Daily cash closing per branch (IMPLEMENTED, Stage 8, D-26). Expected cash = opening cash + cash received from customers - cash refunds - cash expenses - cash paid to suppliers, counting only physical cash recorded since the previous closing (reversals give cash back). Opening cash = the previous closing's counted cash; the first closing takes it by hand. The Owner, or a Manager, Accountant or Salesman of the branch enters the counted cash; the difference is saved, not hidden. One closing per branch per day, in order; a closed day cannot be changed.
- **[C]** Salary payments are expenses in the "Salary/bonus" category, each linked to an employee record (owner, 2026-12-08).
- **PENDING CONFIRMATION:** VAT on sales and purchases.

## 9. Corrections, deletion and audit
- **[C]** Financial records (sales, payments, ledger lines, stock movements, expenses) are never silently edited or deleted.
- **[C]** Corrections are **reversals**: a new record that cancels the old one, with a mandatory reason, by an authorised user (Owner or Manager). IMPLEMENTED for purchases and supplier payments (Stage 3), expenses (Stage 8), and **whole sales and customer payments** (Stage 10, D-28). Stock adjustments are corrected by a new adjustment with a reason.
- **[C]** A reversed sale stays on record, marked "Reversed". Everything not yet returned goes back to stock. The money first lowers the invoice's due; the rest is given back or kept as credit (the same as a return).
- **[C]** A reversed customer payment is owed again: the invoices it paid become due again, its leftover advance disappears, and reports and cash closing take the money back out.
- **[C]** Every important action is written to the audit log (see `../security/AUDIT_LOGGING.md`). IMPLEMENTED (Stage 10).

## 10. Rules enforced from the very first stage (IMPLEMENTED, tested)
| Rule | Where it should live |
|---|---|
| Only one head branch | database partial unique constraint on `Branch.is_head` |
| Branch names and codes unique | `unique=True` |
| Every non-owner user must have a branch | model `clean()` (friendly form message) **and** database CHECK constraint `non_owner_must_have_branch`; `createsuperuser` creates an Owner. IMPLEMENTED |
| A branch with users cannot be deleted | `on_delete=PROTECT` on `User.branch` |
| Owner sees all branches, a manager only their own | `Branch.objects.visible_to(user)`; the same pattern for every later model |
