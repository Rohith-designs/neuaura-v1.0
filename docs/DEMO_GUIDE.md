# NEUAURA V1.0 Demonstration Guide (20-Step Walkthrough)

1. Start the platform with `npm run dev`.
2. Open `http://localhost:5173/` and open 4 browser tabs (or switch roles via Demo Role Selector):
   - Tab 1: **Waiter** (`/waiter`)
   - Tab 2: **Wearable Simulator** (`/simulator`)
   - Tab 3: **Kitchen KDS** (`/kitchen`)
   - Tab 4: **Cashier** (`/cashier`) & **Management** (`/management`)
3. In **Admin** (`/admin`), optionally click **Reset Demo Transactions** for a clean isolated walkthrough.
4. In **Waiter** → **Profile**, pair device `NEU-001` with pairing PIN `1001`. Observe `NEU-001` LED turn **GREEN** in the Simulator tab.
5. In **Waiter** → **Tables**, select **Table 05** and click **Start Session**.
6. In **Assistant**, click **Customer Agrees** to authorize voice capture.
7. Enter or select sample `"Do chicken biryani, ek less spicy, ek bina onion ke, aur do fresh lime soda."` and click **Extract Structured Order**.
8. Verify draft shows Chicken Biryani × 1 (`Less spicy`), Chicken Biryani × 1 (`No onions`), Fresh Lime Soda × 2, Subtotal **₹660**. Click **Confirm & Send to Kitchen**.
9. In **Kitchen KDS**, observe the single ticket arrive immediately via WebSocket. Click **Accept Ticket → Start Preparing → Mark Order READY**.
10. Observe **Waiter** alert banner and **Simulator** `PURPLE` LED + `TWO_SHORT` vibration animation.
11. In **Waiter** → **Orders**, click **Mark Food Served**.
12. Add Round 2 in **Assistant**: `"One more fresh lime soda please."` → Confirm (`₹80`) → Kitchen `READY` → Waiter `SERVED`.
13. Switch **Assistant** to **Feedback** mode and submit `"Biryani taste chala bagundi, kani service konchem late ayyindi."` → Verify `MIXED` sentiment.
14. In **Cashier**, generate the bill for Table 05 (`₹740`), download the PDF receipt, process split payment (**UPI ₹500** + **Cash ₹240**), and click **Close Session**.
15. In **Management** → **Overview**, verify: Settled Sales `₹740`, Closed Visits `1`, Kitchen Tickets `2`, Chicken Biryani `2`, Fresh Lime Soda `3`, Mixed Feedback `1`, Unique Payments `2`, Pending Balance `₹0`.
