import uuid
import random
from datetime import datetime
from flask import Flask, render_template, request, redirect, jsonify
from supabase import create_client, Client


app = Flask(__name__)

SUPABASE_URL = "https://itzsplkigtglstghqhri.supabase.co"
SUPABASE_KEY = "sb_secret_4W7uSs8k8irrGQGdkGl5Gw_U3rSPNBV"

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)


@app.route('/')
def index():
    try:
        products = supabase.table("products").select("*").order("current_stock", desc=False).execute()
        suppliers = supabase.table("suppliers").select("*").execute()
        
        return render_template('index.html', 
                               products=products.data, 
                               suppliers=suppliers.data)
    except Exception as e:
        return f"Database Error: {e}"


@app.route('/add_supplier', methods=['POST'])
def add_supplier():
    
    s_name = request.form.get('s_name', '').strip()
    s_mob = request.form.get('s_mob', '').strip()
    s_gstin = request.form.get('s_gstin', '').strip()
    s_addr = request.form.get('s_addr', '').strip()
    
    try:
        if s_mob:
            existing = supabase.table("suppliers").select("*").eq("mobile", s_mob).execute()
        else:
            existing = supabase.table("suppliers").select("*").eq("name", s_name).execute()
        
        if existing.data:
            return f"<h3>Supplier '{s_name}' (Mob: {s_mob}) is already added! <br><br> <a href='/'>Go Back</a></h3>"

        data = {
            "name": s_name,
            "address": s_addr,
            "gstin": s_gstin,
            "mobile": s_mob
        }
        
        supabase.table("suppliers").insert(data).execute()
        return redirect('/?tab=supplier')
        
    except Exception as e:
        return f"Error adding supplier: {e}"


@app.route('/edit_supplier', methods=['POST'])
def edit_supplier():
    try:
        s_id = request.form['edit_s_id']
        s_name = request.form['edit_s_name'].strip()
        s_mob = request.form['edit_s_mob'].strip()
        s_gstin = request.form['edit_s_gstin'].strip()
        s_addr = request.form['edit_s_addr'].strip()
        
        supabase.table("suppliers").update({
            "name": s_name,
            "mobile": s_mob,
            "gstin": s_gstin,
            "address": s_addr
        }).eq("id", s_id).execute()
        
        return redirect('/')
    except Exception as e:
        return f"Error editing supplier: {e}"

@app.route('/purchase_entry_multi', methods=['POST'])
def purchase_entry_multi():
    data = request.json
    s_id = data.get('supplier_id')
    bill_no = data.get('bill_no')
    bill_date = data.get('bill_date')
    payment_mode = data.get('payment_mode', 'Credit')
    items = data.get('items', [])

    grand_total = 0
    try:
        for item in items:
            grand_total += item['total']
            
            current_product = supabase.table("products").select("current_stock, gst_rate").eq("id", item['id']).execute()
            if current_product.data:
                new_stock = current_product.data[0]['current_stock'] + item['qty']
                gst_rate = current_product.data[0]['gst_rate']
                new_mrp = item['mrp']
                
                if new_mrp > 0:
                    new_selling_price = new_mrp / (1 + (gst_rate / 100.0))
                    supabase.table("products").update({
                        "current_stock": new_stock,
                        "mrp": new_mrp,
                        "selling_price": round(new_selling_price, 2)
                    }).eq("id", item['id']).execute()
                else:
                    supabase.table("products").update({"current_stock": new_stock}).eq("id", item['id']).execute()

            supabase.table("purchase_items").insert({
                "bill_no": bill_no,
                "product_id": item['id'],
                "qty": item['qty'],
                "cost_price": item['cost'],
                "mrp": item['mrp'],
                "discount_percent": item['disc'],
                "total_amount": item['total']
            }).execute()

        purchase_data = {
            "supplier_id": s_id,
            "bill_no": bill_no,
            "bill_date": bill_date,
            "total_amount": grand_total,
            "payment_mode": payment_mode
        }
        supabase.table("purchases").insert(purchase_data).execute()
        
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/api/purchase_history')
def purchase_history():
    try:
        p_res = supabase.table("purchases").select("*").execute()
        i_res = supabase.table("purchase_items").select("*, products(name, part_number, gst_rate)").execute()
        s_res = supabase.table("suppliers").select("id, name").execute()
        
        supplier_dict = {str(s['id']): s['name'] for s in s_res.data} if s_res.data else {}
        
        bills = {}
        for row in p_res.data:
            b_no = row['bill_no']
            s_id_str = str(row['supplier_id'])
            bills[b_no] = {
                'bill_no': b_no,
                'date': row['bill_date'],
                'supplier_name': supplier_dict.get(s_id_str, 'Unknown Supplier'), 
                'supplier_id': row['supplier_id'],
                'payment_mode': row.get('payment_mode', 'Credit'),
                'total': row['total_amount'],
                'items': []
            }
            
        for item in i_res.data:
            b_no = item['bill_no']
            if b_no in bills:
                bills[b_no]['items'].append(item)
                
        bill_list = list(bills.values())
        bill_list.sort(key=lambda x: x['date'], reverse=True)
        return jsonify({"success": True, "data": bill_list})
    except Exception as e:
        print("API Error:", e)
        return jsonify({"success": False, "error": str(e)})

@app.route('/delete_purchase_bill/<bill_no>', methods=['POST'])
def delete_purchase_bill(bill_no):
    try:
        res = supabase.table("purchase_items").select("product_id, qty").eq("bill_no", bill_no).execute()
        if res.data:
            for item in res.data:
                p_res = supabase.table("products").select("current_stock").eq("id", item['product_id']).execute()
                if p_res.data:
                    current_stock = p_res.data[0]['current_stock']
                    supabase.table("products").update({"current_stock": current_stock - item['qty']}).eq("id", item['product_id']).execute()
                    
        supabase.table("purchase_items").delete().eq("bill_no", bill_no).execute()
        supabase.table("purchases").delete().eq("bill_no", bill_no).execute()
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500
        
@app.route('/add_product', methods=['POST'])
def add_product():
    raw_price = request.form.get('price', '0')
    raw_stock = request.form.get('stock', '0')
    
    if raw_price == '': raw_price = '0'
    if raw_stock == '': raw_stock = '0'

    entered_price = float(raw_price)
    gst_rate = int(request.form['gst'])
    price_type = request.form.get('price_type') 

    if price_type == 'with_gst':
        mrp = entered_price
        selling_price = entered_price / (1 + (gst_rate / 100.0))
    else:
        selling_price = entered_price
        mrp = entered_price + (entered_price * (gst_rate / 100.0))
    
    part_no = request.form.get('part_no', '').strip().upper()
    name = request.form.get('name', '').strip().upper()
    
    product_data = {
        "name": request.form['name'],
        "part_number": request.form['part_no'],
        "hsn_code": request.form['hsn'],
        "selling_price": round(selling_price, 2), 
        "mrp": round(mrp, 2),                     
        "gst_rate": gst_rate,
        "current_stock": int(raw_stock)
    }

    try:
        supabase.table("products").insert(product_data).execute()
        return redirect('/?tab=master')
    except Exception as e:
        error_str = str(e)
        
        if '23505' in error_str or 'duplicate key' in error_str:
            return f"<div style='text-align:center; margin-top: 50px; font-family:sans-serif;'><h2>⚠️ Part No. '{part_no}' is already added to the Master!</h2><p>Please go to the Inventory to search and edit it.</p><br><br><a href='/?tab=inventory' style='padding: 10px 20px; background: #3498db; color: white; text-decoration: none; border-radius: 5px; font-weight: bold;'>Go Back to Inventory</a></div>"
                
        return f"Error adding product: {error_str}"
        
@app.route('/get_product_details')
def get_product_details():
    term = request.args.get('term', '').strip()
    try:
        response = supabase.table("products").select("*").or_(f"part_number.eq.{term},name.ilike.%{term}%").execute()

        if response.data:
            results = []
            for prod in response.data:
                purch_res = supabase.table("purchase_items").select("cost_price").eq("product_id", prod['id']).order("id", desc=True).limit(1).execute()
                prod['last_cost'] = purch_res.data[0]['cost_price'] if purch_res.data else 0
                results.append(prod)
            
            return jsonify({"success": True, "items": results})

        return jsonify({"success": False, "error": "Not Found"})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})
        
@app.route('/edit_product', methods=['POST'])
def edit_product():
    try:
        p_id = request.form['edit_id']
        p_part_no = request.form['edit_part_no'].strip().upper() # NAYA: Part No receive kiya
        p_name = request.form['edit_name'].strip().upper()
        p_price = float(request.form['edit_price'])
        
        
        supabase.table("products").update({
            "part_number": p_part_no, 
            "name": p_name,
            "selling_price": p_price
        }).eq("id", p_id).execute()
        
        return redirect('/')
    except Exception as e:
        return f"Error editing product: {e}"
        
@app.route('/sell_multi_products', methods=['POST'])
def sell_multi_products():
    data = request.json['items']
    flat_discount = request.json.get('flat_discount', 0)
    payment_mode = request.json.get('payment_mode', 'Cash')
    sale_date = request.json.get('sale_date') 
    
    customer_name = request.json.get('customer_name', '')
    customer_mobile = request.json.get('customer_mobile', '')
    vehicle_no = request.json.get('vehicle_no', '')
    
    # NEW: Professional Invoice Number Generation (e.g., GB-20260302-4512)
    date_str = datetime.now().strftime("%Y%m%d")
    rand_num = random.randint(1000, 9999)
    invoice_no = f"GB-{date_str}-{rand_num}"
    
    try:
        for item in data:
            taxable = item['rate'] * item['qty']
            gst_total = (taxable * item['gst']) / 100
            
            supabase.table("sales").insert({
                "product_id": item['id'],
                "qty": item['qty'],
                "taxable_value": taxable,
                "cgst": gst_total/2,
                "sgst": gst_total/2,
                "total_bill": item['total'],
                "bill_no": invoice_no,
                "payment_mode": payment_mode,
                "mrp": item['mrp'],
                "discount_percent": item['disc'],
                "sale_date": sale_date,
                "customer_name": customer_name,
                "customer_mobile": customer_mobile,
                "vehicle_no": vehicle_no
            }).execute()
            
            current_product = supabase.table("products").select("current_stock").eq("id", item['id']).execute()
            new_stock = current_product.data[0]['current_stock'] - item['qty']
            supabase.table("products").update({"current_stock": new_stock}).eq("id", item['id']).execute()
            
            ob_res = supabase.table("order_book").select("qty").eq("product_id", item['id']).execute()
            if ob_res.data:
                new_ob_qty = ob_res.data[0]['qty'] + item['qty']
                if new_ob_qty <= 0:
                    supabase.table("order_book").delete().eq("product_id", item['id']).execute()
                else:
                    supabase.table("order_book").update({"qty": new_ob_qty}).eq("product_id", item['id']).execute()
            else:
                if item['qty'] > 0:
                    supabase.table("order_book").insert({"product_id": item['id'], "qty": item['qty']}).execute()

        return jsonify({"success": True, "bill_no": invoice_no})
    except Exception as e:
        return str(e), 500
        
@app.route('/print_bill/<bill_no>')
def print_bill(bill_no):
    response = supabase.table("sales").select("*, products(name, part_number, hsn_code, gst_rate)").eq("bill_no", bill_no).execute()
    
    if response.data:
        items = []
        for row in response.data:
            row_dict = dict(row)
            row_dict['name'] = row['products']['name']
            row_dict['part_number'] = row['products']['part_number']
            row_dict['hsn_code'] = row['products']['hsn_code']
            row_dict['gst_rate'] = row['products']['gst_rate']
            
            # NEW: Clean up the date format to show DD-MM-YYYY
            if row_dict.get('sale_date'):
                try:
                    date_obj = datetime.strptime(row_dict['sale_date'][:10], '%Y-%m-%d')
                    row_dict['formatted_date'] = date_obj.strftime('%d-%m-%Y')
                except Exception:
                    row_dict['formatted_date'] = row_dict['sale_date'][:10]
            else:
                row_dict['formatted_date'] = ""

            items.append(row_dict)
            
        return render_template('bill.html', items=items, bill_no=bill_no)
    return "Bill Not Found"

@app.route('/api/sales_history')
def sales_history():
    try:
        res = supabase.table("sales").select("*, products(name, part_number, gst_rate, selling_price)").execute()
        bills = {}
        for row in res.data:
            b_no = row['bill_no']
            if b_no not in bills:
                bills[b_no] = {
                    'bill_no': b_no,
                    'date': row.get('sale_date') or row.get('created_at', '')[:10], 
                    'payment_mode': row.get('payment_mode', 'Cash'),
                    'total': 0,
                    'items': []
                }
            bills[b_no]['total'] += row['total_bill']
            bills[b_no]['items'].append(row)
            
        bill_list = list(bills.values())
        bill_list.sort(key=lambda x: x['date'], reverse=True)
        return jsonify({"success": True, "data": bill_list})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.route('/delete_sale_bill/<bill_no>', methods=['POST'])
def delete_sale_bill(bill_no):
    try:
        res = supabase.table("sales").select("product_id, qty").eq("bill_no", bill_no).execute()
        if res.data:
            for item in res.data:
                p_res = supabase.table("products").select("current_stock").eq("id", item['product_id']).execute()
                if p_res.data:
                    current_stock = p_res.data[0]['current_stock']
                    supabase.table("products").update({"current_stock": current_stock + item['qty']}).eq("id", item['product_id']).execute()
                    
        supabase.table("sales").delete().eq("bill_no", bill_no).execute()
        
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/pay_supplier', methods=['POST'])
def pay_supplier():
    try:
        s_id = request.form['pay_s_id']
        amt = float(request.form['pay_amount'])
        date = request.form['pay_date']
        mode = request.form['pay_mode']
        ref = request.form.get('pay_ref', '')

        supabase.table("supplier_payments").insert({
            "supplier_id": s_id,
            "amount": amt,
            "payment_date": date,
            "payment_mode": mode,
            "reference_no": ref
        }).execute()
        return redirect('/')
    except Exception as e:
        return f"Error processing payment: {e}"
        
@app.route('/delete_payment/<int:payment_id>', methods=['POST'])
def delete_payment(payment_id):
    try:
        supabase.table("supplier_payments").delete().eq("id", payment_id).execute()
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/supplier_ledger/<int:supplier_id>')
def supplier_ledger(supplier_id):
    try:
        p_res = supabase.table("purchases").select("*").eq("supplier_id", supplier_id).eq("payment_mode", "Credit").execute()
        pay_res = supabase.table("supplier_payments").select("*").eq("supplier_id", supplier_id).execute()

        ledger = []
        total_credit = 0
        total_paid = 0

        for p in p_res.data:
            total_credit += p['total_amount']
            ledger.append({
                "id": p['id'],             
                "date": p['bill_date'],
                "type": "Purchase (Credit)",
                "ref": p['bill_no'],
                "debit": 0,
                "credit": p['total_amount'],
                "is_payment": False        
            })

        for pay in pay_res.data:
            total_paid += pay['amount']
            ledger.append({
                "id": pay['id'],           
                "date": pay['payment_date'],
                "type": f"Payment ({pay['payment_mode']})",
                "ref": pay['reference_no'],
                "debit": pay['amount'],
                "credit": 0,
                "is_payment": True         
            })

        ledger.sort(key=lambda x: x['date'])
        outstanding = total_credit - total_paid

        return jsonify({"success": True, "ledger": ledger, "total_credit": total_credit, "total_paid": total_paid, "outstanding": outstanding})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.route('/api/dashboard')
def dashboard():
    try:
        sales_res = supabase.table("sales").select("total_bill").eq("payment_mode", "Cash").execute()
        total_cash_sales = sum(row['total_bill'] for row in sales_res.data) if sales_res.data else 0
        
        pay_res = supabase.table("supplier_payments").select("amount").eq("payment_mode", "Cash").execute()
        total_cash_payments = sum(row['amount'] for row in pay_res.data) if pay_res.data else 0
        
        purch_res = supabase.table("purchases").select("total_amount").eq("payment_mode", "Cash").execute()
        total_cash_purchases = sum(row['total_amount'] for row in purch_res.data) if purch_res.data else 0
        
        exp_res = supabase.table("expenses").select("amount").eq("payment_mode", "Cash").execute()
        total_cash_expenses = sum(row['amount'] for row in exp_res.data) if exp_res.data else 0
        
        total_cash_out = total_cash_payments + total_cash_purchases
        cash_in_hand = total_cash_sales - total_cash_out
        
        return jsonify({
            "success": True, 
            "cash_in_hand": cash_in_hand,
            "total_cash_sales": total_cash_sales,
            "total_cash_out": total_cash_out
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.route('/api/order_book')
def get_order_book():
    try:
        res = supabase.table("order_book").select("*, products(name, part_number)").execute()
        order_data = res.data

        pi_res = supabase.table("purchase_items").select("product_id, bill_no, cost_price").execute()
        p_res = supabase.table("purchases").select("bill_no, supplier_id, suppliers(name)").execute()

        bill_to_sup = {}
        if p_res.data:
            for p in p_res.data:
                bill_to_sup[p['bill_no']] = p['suppliers']['name'] if p.get('suppliers') else 'Unknown'

        prod_info = {}
        if pi_res.data:
            for pi in pi_res.data:
                prod_info[pi['product_id']] = {
                    'sup': bill_to_sup.get(pi['bill_no'], 'Unknown'),
                    'cost': pi['cost_price']
                }
        
        for item in order_data:
            info = prod_info.get(item['product_id'], {'sup': 'Any Supplier', 'cost': 0})
            item['supplier_name'] = info['sup']
            item['cost_price'] = info['cost']

        return jsonify({"success": True, "data": order_data})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.route('/clear_order/<int:product_id>', methods=['POST'])
def clear_order(product_id):
    try:
        supabase.table("order_book").delete().eq("product_id", product_id).execute()
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.route('/api/supplier_stock/<int:supplier_id>')
def supplier_stock(supplier_id):
    try:
        p_res = supabase.table("purchases").select("bill_no").eq("supplier_id", supplier_id).execute()
        bill_nos = [row['bill_no'] for row in p_res.data]
        
        if not bill_nos:
            return jsonify({"success": True, "data": [], "total_value": 0})
        
        i_res = supabase.table("purchase_items").select("product_id, products(name, part_number, current_stock, selling_price)").in_("bill_no", bill_nos).execute()
        
        stock_dict = {}
        total_stock_value = 0
        
        for item in i_res.data:
            prod = item['products']
            if prod and prod['part_number'] not in stock_dict:
                qty = prod['current_stock']
                price = prod['selling_price'] or 0
                val = qty * price if qty > 0 else 0  
                
                total_stock_value += val
                
                stock_dict[prod['part_number']] = {
                    "part_no": prod['part_number'],
                    "name": prod['name'],
                    "current_stock": qty,
                    "stock_value": val
                }
                
        return jsonify({"success": True, "data": list(stock_dict.values()), "total_value": total_stock_value})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})
   
@app.route('/api/profit_report', methods=['POST'])
def profit_report():
    try:
        data = request.json
        start_date = data.get('start_date')
        end_date = data.get('end_date') 
        
        if not start_date or not end_date:
            return jsonify({"success": False, "error": "Dates not selected"})

        sales_res = supabase.table("sales").select("*").gte("sale_date", start_date).lte("sale_date", end_date).execute()
        
        total_sales = 0
        total_taxable = 0
        total_cost = 0
        supplier_sales = {}
        
        pi_res = supabase.table("purchase_items").select("product_id, cost_price, bill_no").execute()
        p_res = supabase.table("purchases").select("bill_no, supplier_id, suppliers(name)").execute()
        
        bill_to_sup = {}
        if p_res.data:
            for p in p_res.data:
                bill_to_sup[p['bill_no']] = p['suppliers']['name'] if p.get('suppliers') else 'Unknown'
                
        prod_info = {}
        if pi_res.data:
            for pi in pi_res.data:
                prod_info[pi['product_id']] = {
                    'cost': pi['cost_price'],
                    'sup': bill_to_sup.get(pi['bill_no'], 'Unknown')
                }
                
        for sale in sales_res.data:
            total_sales += sale['total_bill']
            total_taxable += sale['taxable_value']
            pid = sale['product_id']
            qty = sale['qty']
            
            info = prod_info.get(pid, {'cost': 0, 'sup': 'Unknown / Old Stock'})
            cost_val = info['cost'] * qty
            total_cost += cost_val
            
            sup_name = info['sup']
            if sup_name not in supplier_sales:
                supplier_sales[sup_name] = 0
            supplier_sales[sup_name] += sale['total_bill']
            
        net_profit = total_taxable - total_cost
        
        sup_list = [{"name": k, "amount": v} for k, v in supplier_sales.items()]
        sup_list.sort(key=lambda x: x['amount'], reverse=True)
        
        return jsonify({
            "success": True,
            "total_sales": total_sales,
            "total_profit": net_profit,
            "supplier_sales": sup_list
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.route('/api/balance_sheet')
def balance_sheet():
    try:
        sales_res = supabase.table("sales").select("total_bill").eq("payment_mode", "Cash").execute()
        total_cash_sales = sum(row['total_bill'] for row in sales_res.data) if sales_res.data else 0
        
        pay_res = supabase.table("supplier_payments").select("amount").eq("payment_mode", "Cash").execute()
        total_cash_payments = sum(row['amount'] for row in pay_res.data) if pay_res.data else 0
        
        purch_res = supabase.table("purchases").select("total_amount").eq("payment_mode", "Cash").execute()
        total_cash_purchases = sum(row['total_amount'] for row in purch_res.data) if purch_res.data else 0
        
        cash_in_hand = total_cash_sales - (total_cash_payments + total_cash_purchases)

        
        products_res = supabase.table("products").select("id, current_stock").gt("current_stock", 0).execute()
        
        total_stock_value = 0
        if products_res.data:
            pi_res = supabase.table("purchase_items").select("product_id, cost_price").execute()
            cost_dict = {}
            if pi_res.data:
                for pi in pi_res.data:
                    cost_dict[pi['product_id']] = pi['cost_price']
            
            for prod in products_res.data:
                pid = prod['id']
                stock = prod['current_stock']
                cost = cost_dict.get(pid, 0) 
                total_stock_value += (stock * cost)

        credit_purchases = supabase.table("purchases").select("total_amount").eq("payment_mode", "Credit").execute()
        total_credit_purchased = sum(row['total_amount'] for row in credit_purchases.data) if credit_purchases.data else 0

        all_payments = supabase.table("supplier_payments").select("amount").execute()
        total_paid_to_suppliers = sum(row['amount'] for row in all_payments.data) if all_payments.data else 0

        total_supplier_payables = total_credit_purchased - total_paid_to_suppliers
        if total_supplier_payables < 0:
            total_supplier_payables = 0 

        total_assets = cash_in_hand + total_stock_value
        net_worth = total_assets - total_supplier_payables

        return jsonify({
            "success": True,
            "cash_in_hand": cash_in_hand,
            "total_stock_value": total_stock_value,
            "total_assets": total_assets,
            "total_payables": total_supplier_payables,
            "net_worth": net_worth
        })

    except Exception as e:
        print("Balance Sheet Error:", e)
        return jsonify({"success": False, "error": str(e)})

@app.route('/add_expense', methods=['POST'])
def add_expense():
    try:
        data = {
            "exp_date": request.form['exp_date'],
            "category": request.form['category'],
            "amount": float(request.form['amount']),
            "payment_mode": request.form['payment_mode'],
            "description": request.form.get('description', '')
        }
        supabase.table("expenses").insert(data).execute()
        return redirect('/?tab=expense_tab')
    except Exception as e:
        return f"Error adding expense: {e}"

@app.route('/api/expenses')
def get_expenses():
    try:
        res = supabase.table("expenses").select("*").order("exp_date", desc=True).execute()
        return jsonify({"success": True, "data": res.data})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.route('/edit_expense', methods=['POST'])
def edit_expense():
    try:
        exp_id = request.form['edit_exp_id']
        data = {
            "exp_date": request.form['edit_exp_date'],
            "category": request.form['edit_category'],
            "amount": float(request.form['edit_amount']),
            "payment_mode": request.form['edit_payment_mode'],
            "description": request.form.get('edit_description', '')
        }
        supabase.table("expenses").update(data).eq("id", exp_id).execute()
        return redirect('/?tab=expense_tab')
    except Exception as e:
        return f"Error editing expense: {e}"

@app.route('/delete_expense/<int:exp_id>', methods=['POST'])
def delete_expense(exp_id):
    try:
        supabase.table("expenses").delete().eq("id", exp_id).execute()
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.route('/delete_product/<int:product_id>', methods=['POST'])
def delete_product(product_id):
    try:
        supabase.table("products").delete().eq("id", product_id).execute()
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

# ====================================================================
# SMART UPDATE ROUTES (ONLY UPDATES THE DIFFERENCE IN STOCK)
# ====================================================================

@app.route('/update_sale_bill', methods=['POST'])
def update_sale_bill():
    try:
        data = request.json
        bill_no = data['bill_no']
        new_items = data['items']

        # 1. Puraane items database se nikalo
        old_res = supabase.table("sales").select("id, product_id, qty").eq("bill_no", bill_no).execute()
        old_items = old_res.data if old_res.data else []
        
        # Dictionaries banao compare karne ke liye
        old_dict = {item['product_id']: item for item in old_items}
        new_dict = {item['id']: item for item in new_items}

        # 2. JO ITEMS BILL SE HATA DIYE GAYE HAIN (Remove hue hain)
        for old_pid, old_data in old_dict.items():
            if old_pid not in new_dict:
                # Unka stock wapas godown me daal do
                p_res = supabase.table("products").select("current_stock").eq("id", old_pid).execute()
                if p_res.data:
                    new_stock = p_res.data[0]['current_stock'] + old_data['qty']
                    supabase.table("products").update({"current_stock": new_stock}).eq("id", old_pid).execute()
                # Bill se entry delete kar do
                supabase.table("sales").delete().eq("id", old_data['id']).execute()

        # 3. JO ITEMS NAYE HAIN YA JINKI QTY CHANGE HUI HAI
        for new_pid, new_data in new_dict.items():
            qty_diff = 0
            is_new_item = False
            
            if new_pid in old_dict:
                # Agar item pehle se tha, toh sirf farq nikalo
                old_qty = old_dict[new_pid]['qty']
                new_qty = new_data['qty']
                qty_diff = new_qty - old_qty 
            else:
                # Agar naya item add kiya hai
                is_new_item = True
                qty_diff = new_data['qty']

            # Agar quantity mein koi farq hai, tabhi stock update karo
            if qty_diff != 0:
                p_res = supabase.table("products").select("current_stock").eq("id", new_pid).execute()
                if p_res.data:
                    # Naya stock = Puraana stock - farq (Agar zyada becha toh minus, kam becha toh plus)
                    new_stock = p_res.data[0]['current_stock'] - qty_diff
                    supabase.table("products").update({"current_stock": new_stock}).eq("id", new_pid).execute()

            # Bill ki details update/insert karo
            taxable = new_data['rate'] * new_data['qty']
            gst_total = (taxable * new_data['gst']) / 100
            sale_record = {
                "product_id": new_pid, "qty": new_data['qty'], "taxable_value": taxable,
                "cgst": gst_total / 2, "sgst": gst_total / 2, "total_bill": new_data['total'],
                "bill_no": bill_no, "payment_mode": data.get('payment_mode', 'Cash'),
                "mrp": new_data['mrp'], "discount_percent": new_data['disc'],
                "sale_date": data.get('sale_date'), "customer_name": data.get('customer_name', ''),
                "customer_mobile": data.get('customer_mobile', ''), "vehicle_no": data.get('vehicle_no', '')
            }

            if is_new_item:
                supabase.table("sales").insert(sale_record).execute()
            else:
                old_id = old_dict[new_pid]['id']
                supabase.table("sales").update(sale_record).eq("id", old_id).execute()

        return jsonify({"success": True, "bill_no": bill_no})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route('/update_purchase_bill', methods=['POST'])
def update_purchase_bill():
    try:
        data = request.json
        bill_no = data['bill_no']
        s_id = data.get('supplier_id')
        new_items = data['items']
        grand_total = 0

        # 1. Puraane items nikalo
        old_res = supabase.table("purchase_items").select("id, product_id, qty").eq("bill_no", bill_no).execute()
        old_items = old_res.data if old_res.data else []

        old_dict = {item['product_id']: item for item in old_items}
        new_dict = {item['id']: item for item in new_items}

        # 2. JO ITEMS BILL SE HATA DIYE HAIN
        for old_pid, old_data in old_dict.items():
            if old_pid not in new_dict:
                # Unka stock wapas minus karo
                p_res = supabase.table("products").select("current_stock").eq("id", old_pid).execute()
                if p_res.data:
                    new_stock = p_res.data[0]['current_stock'] - old_data['qty']
                    supabase.table("products").update({"current_stock": new_stock}).eq("id", old_pid).execute()
                supabase.table("purchase_items").delete().eq("id", old_data['id']).execute()

        # 3. JO ITEMS NAYE HAIN YA UPDATE HUE HAIN
        for new_pid, new_data in new_dict.items():
            grand_total += new_data['total']
            qty_diff = 0
            is_new_item = False
            
            if new_pid in old_dict:
                qty_diff = new_data['qty'] - old_dict[new_pid]['qty'] 
            else:
                is_new_item = True
                qty_diff = new_data['qty']

            # Stock aur MRP Update karo (Agar qty ya rate change hua hai)
            p_res = supabase.table("products").select("current_stock, gst_rate").eq("id", new_pid).execute()
            if p_res.data:
                curr_stock = p_res.data[0]['current_stock']
                gst_rate = p_res.data[0]['gst_rate']
                
                update_payload = {}
                if qty_diff != 0:
                    update_payload["current_stock"] = curr_stock + qty_diff
                
                if new_data['mrp'] > 0:
                    new_sp = new_data['mrp'] / (1 + (gst_rate / 100.0))
                    update_payload["mrp"] = new_data['mrp']
                    update_payload["selling_price"] = round(new_sp, 2)
                    
                if update_payload:
                    supabase.table("products").update(update_payload).eq("id", new_pid).execute()

            pi_record = {
                "bill_no": bill_no, "product_id": new_pid, "qty": new_data['qty'],
                "cost_price": new_data['cost'], "mrp": new_data['mrp'],
                "discount_percent": new_data['disc'], "total_amount": new_data['total']
            }

            if is_new_item:
                supabase.table("purchase_items").insert(pi_record).execute()
            else:
                supabase.table("purchase_items").update(pi_record).eq("id", old_dict[new_pid]['id']).execute()

        # 4. Main Purchase Entry ko Update karo
        supabase.table("purchases").update({
            "supplier_id": s_id, "bill_date": data.get('bill_date'),
            "total_amount": grand_total, "payment_mode": data.get('payment_mode')
        }).eq("bill_no", bill_no).execute()

        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500
     
if __name__ == '__main__':
    app.run(debug=True)