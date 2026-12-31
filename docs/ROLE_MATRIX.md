# Roles and approvals (T-109, D-23)

One role per user, chosen on the user form under "Job Role". The role gives the groups; a second role is added only for a
small team that shares work, never for two sides of one approval.

| Role | What it does | Odoo groups |
|---|---|---|
| Sales Advisor | Own leads, quotations, deposits requests, test drives. No cost and no margin. | `sales_team.group_sale_salesman`, `industry360_automotive.group_vehicle_user` |
| Branch Manager | All deals of the branch; approves discounts within the manager limit, cancellations, returns and deposit decisions. | `sales_team.group_sale_salesman_all_leads`, `industry360_automotive.group_vehicle_manager`, `stock.group_stock_user` |
| General Manager | Approves above every limit: discounts, purchase orders and payments. Reads the books. | `sales_team.group_sale_manager`, `industry360_vehicle_deals.group_vehicle_general_manager`, `purchase.group_purchase_manager`, `industry360_finance_controls.group_payment_approver` |
| Cashier | Confirms the deposits received. | `industry360_vehicle_management.group_vehicle_cashier` |
| Storekeeper | Receives, inspects, transfers and delivers vehicles. | `stock.group_stock_user`, `industry360_automotive.group_vehicle_user` |
| Purchasing Officer | Requests for quotation, orders and shipments; orders above the limit wait for approval. | `purchase.group_purchase_user`, `industry360_automotive.group_vehicle_user` |
| Accountant | Prepares invoices, bills, payments and entries. Does not approve payments. | `account.group_account_user`, `industry360_finance_controls.group_vehicle_finance` |
| Finance Manager | Approves payments, credit notes and entries; locks, closes and reopens periods. | `account.group_account_manager`, `account.group_account_user`, `industry360_finance_controls.group_vehicle_finance` |
| HR Officer | Employee files, attendance, leave, recruitment and payroll inputs. | `hr.group_hr_user`, `hr_holidays.group_hr_holidays_user`, `hr_attendance.group_hr_attendance_user`, `hr_recruitment.group_hr_recruitment_user` |
| HR Manager | Approves vacancies, closes the payroll inputs and approves settlements. | `hr.group_hr_manager`, `hr_holidays.group_hr_holidays_manager`, `hr_attendance.group_hr_attendance_manager`, `hr_recruitment.group_hr_recruitment_manager`, `hr_expense.group_hr_expense_manager` |
| Auditor | Reads the accounting, changes nothing. | `account.group_account_readonly` |

Payroll (Enterprise): the HR Officer role also prepares payslips and the HR Manager role manages payroll.

| Decision | Prepared by | Approved by |
|---|---|---|
| Discount | Sales Advisor | Within the advisor limit nobody; then Branch Manager; then General Manager |
| Cancellation, return, deposit refund or retention | Sales Advisor | Branch Manager |
| Purchase order from 50,000 SAR | Purchasing Officer | General Manager |
| Vendor payment, refund | Accountant | Finance Manager or General Manager, never the preparer |
| Credit note, manual entry | Accountant | Finance Manager, never the preparer |
| Month-end close | Accountant | Finance Manager, never the preparer |
| Vacancy, payroll inputs, final settlement | HR Officer | HR Manager |
| Payslips | HR Officer | HR Manager, never the preparer |
| Final settlement | HR Officer | HR Manager, never the reviewer |
