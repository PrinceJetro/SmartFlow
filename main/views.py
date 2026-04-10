import csv
import smtplib
import ssl
from datetime import timedelta
import random
import string
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm
from django.db.models import Q, Sum, Count, F, FloatField
from django.http import HttpResponse
from django.utils import timezone
from django.views.decorators.http import require_POST
from functools import wraps
from django.http import HttpResponseForbidden, Http404

from main.helper.gemini_ai import generate_business_insight

from .forms import RetailerSignUpForm
from .models import (
    Product, UserInventory, Sale, Profile,
    Order, OrderItem
)
from django.contrib.auth import authenticate

from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime, timedelta
from django.utils.safestring import mark_safe
from django.urls import reverse
import smtplib
import ssl
from email.message import EmailMessage

from .forms import ProfileUpdateForm, UserUpdateForm
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth import update_session_auth_hash

def home(request):
    return render(request, 'home.html')



def generate_random_barcode(length=12):
    return ''.join(random.choices(string.ascii_uppercase + string.digits, k=length))

@login_required
def inventory(request):
    user_inventory = UserInventory.objects.filter(user=request.user).order_by("product__name")
    # If not owner and no inventory, show owner's inventory
    profile = getattr(request.user, 'profile', None)
    if profile and profile.role != "owner":
        # Find the owner's profile for this business
        owner_profile = Profile.objects.filter(business_name=profile.business_name, role="owner").first()
        if owner_profile:
            user_inventory = UserInventory.objects.filter(user=owner_profile.user).order_by("product__name")
    
    # Calculate various stats
    stats = {
        'total_products': user_inventory.count(),
        'total_items': user_inventory.aggregate(Sum('quantity'))['quantity__sum'] or 0,
        'in_stock': user_inventory.filter(quantity__gt=0).count(),
        'out_of_stock': user_inventory.filter(quantity=0).count(),
    }
    
    if request.method == "POST":
        id = request.POST.get("id")
        action = request.POST.get("action")
        quantity = int(request.POST.get("quantity", 1))  # Default to 1 if not specified
        
        try:
            product = Product.objects.filter(id=id).first()
            if not product:
                messages.error(request, "Product not found!")
            else:
                # If not owner, modify owner's inventory
                target_user = request.user
                if profile and profile.role != "owner":
                    owner_profile = Profile.objects.filter(business_name=profile.business_name, role="owner").first()
                    if owner_profile:
                        target_user = owner_profile.user
                inventory_entry, created = UserInventory.objects.get_or_create(
                    user=target_user,
                    product=product
                )
                
                if action == "add":
                    inventory_entry.quantity += quantity
                    inventory_entry.save() 
                    messages.success(
                        request, 
                        f"Added {quantity} unit(s) of {product.name}. New stock: {inventory_entry.quantity}"
                    )
                    return redirect('inventory')
                
                elif action == "sell":
                    if inventory_entry.quantity >= quantity:
                        inventory_entry.quantity -= quantity
                        inventory_entry.save()
                        Sale.objects.create(
                            user=request.user,
                            product=product,
                            quantity=quantity,
                            price=inventory_entry.price
                        )
                        messages.success(
                            request,
                            f"Sold {quantity} unit(s) of {product.name}. New stock: {inventory_entry.quantity}"
                        )
                        return redirect('inventory')
                    else:
                        messages.error(
                            request,
                            f"Not enough stock! Only {inventory_entry.quantity} unit(s) available for {product.name}"
                        )
        
        except Exception as e:
            messages.error(request, f"Error processing request: {str(e)}")
    
    return render(request, 'inventory.html', {
        'user_inventory': user_inventory,
        'stats': stats,  # Pass all stats to template
    })



from django.shortcuts import render, redirect
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from .models import Product, UserInventory, Sale
import logging

logger = logging.getLogger(__name__)

@login_required
def point_of_sale(request):
    if 'cart' not in request.session:
        request.session['cart'] = {}

    cart = request.session['cart']
    scanned_product = None
    barcode = request.POST.get('barcode', '').strip().upper() if request.method == "POST" else ''
    action = request.POST.get('action')
    quantity = int(request.POST.get('quantity', 1))
    search_query = request.GET.get('q', '').strip()
    print(search_query)
    sku = request.POST.get('sku', '').strip()
    # Determine target user for inventory actions
    profile = getattr(request.user, 'profile', None)
    target_user = request.user
    if profile and profile.role != "owner":
        owner_profile = Profile.objects.filter(business_name=profile.business_name, role="owner").first()
        if owner_profile:
            target_user = owner_profile.user
    if not sku:
        product = Product.objects.filter(barcode=barcode).first()
        sku = product.sku if product else ''
    
    # Handle search query
    search_results = []
    if search_query:
        # Use owner's inventory for managers/sales reps
        search_user = request.user
        if profile and profile.role != "owner":
            owner_profile = Profile.objects.filter(business_name=profile.business_name, role="owner").first()
            if owner_profile:
                search_user = owner_profile.user
        search_results = Product.objects.filter(
            Q(name__icontains=search_query) |
            Q(barcode__icontains=search_query),
            userinventory__user=search_user
        ).distinct().order_by('name')[:10]
    
    if request.headers.get("HX-Request") == "true":
        return render(request, "search_results.html", {
            "search_results": search_results
        })

    # Handle POST actions
    if request.method == "POST" and action:
        try:
            product = Product.objects.filter(sku=sku).first()
            if not product:
                product = Product.objects.filter(barcode=barcode).first()

            if not product:
                messages.warning(request, mark_safe(
                    f"Product with this barcode/sku does not exist. <a href='{reverse('create_product')}?barcode={barcode}' class='btn btn-sm btn-outline-primary ms-2'>Click here to create</a>"
                    )
                    )
                return redirect('point_of_sale')

            if action == 'add':
                print(f'add action with sku: {sku}')
                if sku in cart:
                    print(f"Product {product.name} already in cart, updating quantity")
                    cart[sku]['quantity'] += quantity
                else:
                    inventory = UserInventory.objects.get(user=target_user, product=product)
                    cart[sku] = {
                        'product_id': product.id,
                        'name': product.name,
                        'quantity': quantity,
                        'price': float(inventory.price),
                        'sku': product.sku
                    }
                messages.success(request, f"Added {product.name} to cart")

            elif action == 'update':
                print(f'update action with sku: {sku}')
                if sku in cart:
                    if quantity <= 0:
                        messages.error(request, "Quantity must be greater than zero.")
                        return redirect('point_of_sale')
                    if quantity > UserInventory.objects.get(user=target_user, product=product).quantity:
                        messages.error(request, f"Cannot update quantity to {quantity} for {product.name}. Only {UserInventory.objects.get(user=target_user, product=product).quantity} available.")
                        return redirect('point_of_sale')
                    cart[sku]['quantity'] = quantity
                    messages.success(request, f"Updated quantity for {product.name}")
                else:
                    messages.warning(request, "Product not found in cart")

            elif action == 'remove':
                if sku in cart:
                    del cart[sku]
                    messages.success(request, f"Removed {product.name} from cart")
                else:
                    messages.warning(request, "Product not found in cart")

            elif action == 'clear':
                cart.clear()
                messages.success(request, "Cart cleared")

            if request.method == "POST" and request.POST.get('action') == 'checkout':
                payment_method = request.POST.get('payment_method')
                if not payment_method:
                    messages.error(request, "Please select a payment method.")
                    return redirect('point_of_sale')
                # Proceed with checkout logic...
                # You can log/save the payment_method for records.

            request.session['cart'] = cart
            request.session.modified = True
            return redirect('point_of_sale')

        except UserInventory.DoesNotExist:
            messages.warning(request, mark_safe(
                    f"You don't have {product.name} in your inventory. <a href='{reverse('create_product')}?barcode={barcode}' class='btn btn-sm btn-outline-primary ms-2'>Click here to add to inventory</a>"
                    )
                    )

            return redirect('point_of_sale')
        except Exception as e:
            logger.exception("Unexpected error in POS view")
            messages.error(request, f"Error processing action: {str(e)}")
            return redirect('point_of_sale')

    # sku scan lookup
    elif request.method == "POST" and sku:
        try:
            scanned_product = Product.objects.filter(sku=sku).first()
            if scanned_product:
                messages.success(request, f"Product found: {scanned_product.name}")
            else:
                messages.warning(request, f"No product found with sku: {sku}")
        except Exception as e:
            logger.exception("Error during sku scan")
            messages.error(request, f"Error scanning sku: {str(e)}")

    # Prepare cart items
    cart_items = []
    total_price = 0

    for code, item_data in list(cart.items()):  # safer with list()
        try:
            product = Product.objects.get(id=item_data['product_id'])
            inventory = UserInventory.objects.get(user=target_user, product=product)
            qty = item_data['quantity']
            price = item_data.get('price', float(inventory.price))
            subtotal = price * qty

            cart_items.append({
                'product': product,
                'quantity': qty,
                'price': price,
                'subtotal': subtotal
            })
            total_price += subtotal

        except (Product.DoesNotExist, UserInventory.DoesNotExist):
            del cart[code]
            request.session.modified = True

    context = {
        'scanned_product': scanned_product,
        'cart_items': cart_items,
        'total_price': total_price,
        'search_results': search_results,
        'search_query': search_query,
    }

    return render(request, 'point_of_sale.html', context)

    


def register(request):
    if request.method == 'POST':
        form = RetailerSignUpForm(request.POST)
        if form.is_valid():
            user = form.save()
            user.refresh_from_db()  # get Profile instance
            profile = user.profile
            profile.business_name = form.cleaned_data.get('business_name')
            profile.address = form.cleaned_data.get('address')
            profile.city = form.cleaned_data.get('city')
            profile.state = form.cleaned_data.get('state')
            profile.country = form.cleaned_data.get('country')
            profile.phone = form.cleaned_data.get('phone')
            profile.store_description = form.cleaned_data.get('store_description')
            profile.save()

            login(request, user)
            return redirect('home')
    else:
        form = RetailerSignUpForm()

    return render(request, 'register.html', {'form': form})

def user_login(request):
    if request.method == 'POST':
        identifier = request.POST.get('username')
        password = request.POST.get('password')
        user = None
        # Try to authenticate by username first
        user = authenticate(request, username=identifier, password=password)
        if not user:
            # Try to authenticate by email
            try:
                user_obj = User.objects.get(email=identifier)
                user = authenticate(request, username=user_obj.username, password=password)
            except User.DoesNotExist:
                user = None
        if user:
            login(request, user)
            if hasattr(user, 'bank_profile'):
                return redirect('bank_dashboard')
            else:
                return redirect('inventory')
        else:
            messages.error(request, "Invalid username/email or password.")
        # Re-render form with error
        return render(request, 'login.html', {'form': AuthenticationForm(request, data=request.POST)})
    else:
        form = AuthenticationForm()
    return render(request, 'login.html', {'form': form})

def logout_view(request):
    logout(request)
    return redirect('login') 



from django.db.models import Subquery
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from .models import Product, UserInventory

@login_required
def create_product(request):
    barcode = request.GET.get('barcode', '').strip()
    matched_products = []
    action = request.POST.get("action")

    if barcode:
        matched_products = Product.objects.filter(barcode=barcode)

    # ✅ Action: Add product to inventory (for existing products)
    if request.method == "POST" and action == "update_inventory":
        print("Updating inventory for existing product")
        price = request.POST.get("price")
        barcode = request.POST.get("barcode", "").strip()
        quantity = request.POST.get("quantity", "").strip()
        expiration_date = request.POST.get('expiration_date')

        if not (price and barcode):
            messages.error(request, "All fields are required.")
            return redirect("create_product")

        try:
            product = Product.objects.get(barcode=barcode)
        except Product.DoesNotExist:
            messages.error(request, "Product not found.")
            return redirect("create_product")

        # ✅ Compute new quantity
        try:
            incoming_quantity = int(quantity)
        except (ValueError, TypeError):
            incoming_quantity = 0

        # Add to owner's inventory if not owner
        profile = getattr(request.user, 'profile', None)
        target_user = request.user
        if profile and profile.role != "owner":
            owner_profile = Profile.objects.filter(business_name=profile.business_name, role="owner").first()
            if owner_profile:
                target_user = owner_profile.user

        existing_inventory = UserInventory.objects.filter(user=target_user, product=product).first()
        if existing_inventory:
            new_quantity = existing_inventory.quantity + incoming_quantity
        else:
            new_quantity = incoming_quantity

        # ✅ Create or update inventory
        inventory, created = UserInventory.objects.update_or_create(
            user=target_user,
            product=product,
            defaults={'price': price, 'quantity': new_quantity, 'expiration_date': expiration_date}
        )

        if created:
            messages.success(request, f"Added '{product.name}' to your inventory.")
        else:
            messages.info(request, f"'{product.name}' was already in your inventory. Quantity updated.")

        return redirect("create_product")

    # ✅ Action: Create brand new product
    elif request.method == "POST" and action == "create":
        print("Creating new product")
        name = request.POST.get("name", "").title().strip()
        price = request.POST.get("price")
        barcode = request.POST.get("barcode", "").strip()
        quantity = request.POST.get("quantity", "").strip()
        first_two = name[:2].lower()
        expiration_date = request.POST.get('expiration_date')

        if not (name and price and barcode and quantity):
            messages.error(request, "All fields are required.")
            return redirect("create_product")

        existing_product = Product.objects.filter(barcode=barcode).first()
        if existing_product:
            messages.error(request, f"A product with barcode '{barcode}' already exists as '{existing_product.name}'.")
            return redirect("create_product")

        product = Product.objects.create(name=name, barcode=barcode)
        first_two = name[:2].lower()
        sku = f"{first_two}{product.id}"
        product.sku = sku
        product.save()

        # Add to owner's inventory if not owner
        profile = getattr(request.user, 'profile', None)
        target_user = request.user
        if profile and profile.role != "owner":
            owner_profile = Profile.objects.filter(business_name=profile.business_name, role="owner").first()
            if owner_profile:
                target_user = owner_profile.user
        UserInventory.objects.create(
            user=target_user,
            product=product,
            price=price,
            quantity=quantity,
            expiration_date=expiration_date
        )
        messages.success(request, f"Product '{name}' created and added to your inventory.")
        return redirect("create_product")

    return render(request, "create_product.html", {
        "barcode": barcode,
        "matched_products": matched_products
    })


@login_required
def create_product_without_barcode(request):
    if request.method == "POST":
        name = request.POST.get("name", "").title().strip()
        price = request.POST.get("price")
        quantity = request.POST.get("quantity", "").strip()
        first_two = name[:2].lower()
        random_barcode = generate_random_barcode()

        if not (name and price and quantity):
            messages.error(request, "All fields are required.")
            return redirect("create_product_without_barcode")

        product = Product.objects.create(name=name)
        first_two = name[:2].lower()
        sku = f"{first_two}{product.id}"
        product.sku = sku
        product.barcode = random_barcode
        product.save()
        # Add to owner's inventory if not owner
        profile = getattr(request.user, 'profile', None)
        target_user = request.user
        if profile and profile.role != "owner":
            owner_profile = Profile.objects.filter(business_name=profile.business_name, role="owner").first()
            if owner_profile:
                target_user = owner_profile.user
        UserInventory.objects.create(
            user=target_user,
            product=product,
            price=price,
            quantity=quantity
        )
        messages.success(request, f"Product '{name}' created and added to your inventory.")
        return redirect("create_product")

    return render(request, "create_product_without_barcode.html")


@login_required
def auto_add_product(request):
    if request.method == "POST":
        name = request.POST.get("name", "").title().strip()
        price = request.POST.get("price")
        barcode = request.POST.get("barcode", "").strip()
        print(f"Auto-adding product: {name}, {price}, {barcode}")

        if name and price and barcode:
            product = Product.objects.get(barcode=barcode)

            UserInventory.objects.get_or_create(
                user=request.user,
                product=product,
                defaults={'price': price}
            )

            messages.success(request, f"Product '{name}' added to your inventory.")
            return redirect("create_product")
        else:
            messages.error(request, "All fields are required.")

    return redirect('create_product')


from .helper.gemini_ai import generate_business_insight


@login_required
def sales_history(request):
    sales = Sale.objects.filter(user=request.user).order_by('-timestamp')
    all_products = UserInventory.objects.filter(
        user=request.user
    ).order_by("product__name")

    product_id = request.GET.get('product')
    if product_id:
        sales = sales.filter(product_id=product_id)

    total_sales = sales.aggregate(
        total=Sum(F('price') * F('quantity'), output_field=FloatField())
    )['total'] or 0

    total_quantity = sales.aggregate(
        total_qty=Sum('quantity')
    )['total_qty'] or 0

    sales_count = sales.count()
    avg_sale = total_sales / sales_count if sales_count else 0

    # 🔥 Get top-selling product
    top_sale = sales.first()
    top_product = top_sale.product.name if top_sale else "No sales yet"

    # 🔥 Get stock level for selected/top product
    selected_inventory = None
    if product_id:
        selected_inventory = UserInventory.objects.filter(
            user=request.user,
            product_id=product_id
        ).first()
    elif top_sale:
        selected_inventory = UserInventory.objects.filter(
            user=request.user,
            product=top_sale.product
        ).first()

    stock_level = selected_inventory.quantity if selected_inventory else 0

    # 🔥 Gemini AI insight
    try:
        insight = generate_business_insight(
            business_name=request.user.profile.business_name,
            top_product=top_product,
            total_sales=round(total_sales, 2),
            total_quantity=total_quantity,
            avg_sale=round(avg_sale, 2),
            stock_level=stock_level,
        )
    except Exception as e:
        insight = "Unable to generate AI insight at this time."
        print(f"Error generating AI insight: {str(e)}")

    context = {
        'sales': sales,
        'all_products': all_products,
        'total_sales': round(total_sales, 2),
        'total_quantity': total_quantity,
        'sales_count': sales_count,
        'avg_sale': round(avg_sale, 2),
        'start_of_week': timezone.now() - timedelta(days=7),
        'insight': insight,  # ✅ send to template
        'top_product': top_product,
        'stock_level': stock_level,
    }
    print(insight)

    return render(request, 'sales_history.html', context)

@login_required
def export_sales(request):
    # Export only current user's sales; modify for admin/global view
    sales = Sale.objects.filter(user=request.user).order_by('-timestamp')

    # Optional: Apply product filter like in sales_history
    product_id = request.GET.get('product')
    if product_id:
        sales = sales.filter(product_id=product_id)

    response = HttpResponse(content_type='text/csv')
    filename = f"sales_export_{datetime.now().strftime('%Y-%m-%d')}.csv"
    response['Content-Disposition'] = f'attachment; filename="{filename}"'

    writer = csv.writer(response)
    writer.writerow(['Date', 'Product', 'Quantity', 'Total (Price x Qty)', 'Timestamp'])

    for sale in sales:
        total = sale.price * sale.quantity
        writer.writerow([
            sale.timestamp.date(),
            sale.product.name,
            sale.quantity,
            f"{total:.2f}",
            sale.timestamp.strftime('%Y-%m-%d %H:%M:%S'),
        ])

    return response



import json
from django.utils import timezone
@login_required
def sales_chart(request):
    # Default to last 30 days of data
    end_date = timezone.now()
    start_date = end_date - timedelta(days=30)
    
    # Get daily sales data
    daily_sales = Sale.objects.filter(
        user=request.user,
        timestamp__gte=start_date,
        timestamp__lte=end_date
    ).extra({
        'date': "date(timestamp)"
    }).values('date').annotate(
        total=Sum('price'),
        count=Count('id')
    ).order_by('date')
    
    dates = []
    totals = []
    counts = []
    
    for day in daily_sales:
        date_obj = day['date']  # already a datetime.date
        dates.append(date_obj.strftime('%b %d'))
        totals.append(float(day['total']))
        counts.append(day['count'])
    # Top selling products
    top_products = Sale.objects.filter(
        user=request.user,
        timestamp__gte=start_date,
        timestamp__lte=end_date
    ).values('product__name').annotate(
        total=Sum('price'),
        quantity=Sum('quantity')
    ).order_by('-quantity')[:5]
    
    context = {
    'dates': json.dumps(dates),
    'totals': json.dumps(totals),
    'counts': json.dumps(counts),
    'top_products': top_products,
    'start_date': start_date.date(),
    'end_date': end_date.date()
    }
    return render(request, 'sales_chart.html', context)





def store_list(request):
    query = request.GET.get('q')
    stores = Profile.objects.all()

    if query:
        stores = stores.filter(
            Q(business_name__icontains=query) |
            Q(address__icontains=query) |
            Q(city__icontains=query) |
            Q(state__icontains=query) |
            Q(country__icontains=query) |
            Q(phone__icontains=query) |
            Q(store_description__icontains=query) |
            Q(user__username__icontains=query)
        )

    return render(request, 'store_list.html', {'stores': stores, 'query': query})




def store_detail(request, store_id):
    store = get_object_or_404(Profile, id=store_id)

    # Get search query
    query = request.GET.get('q', '')

    # Filter inventory
    inventory = UserInventory.objects.filter(
        user=store.user,
        quantity__gt=0,
        product__name__icontains=query
    ).select_related('product').order_by('product__name')

    # Get cart from session or initialize
    cart = request.session.get('cart', {})
    cart_items = []
    total = 0

    # Prepare cart items with product details
    for product_id, item in cart.items():
        if str(store_id) in item.get('stores', {}):
            product = get_object_or_404(Product, id=product_id)
            quantity = item['stores'][str(store_id)]['quantity']
            price = item['stores'][str(store_id)]['price']
            subtotal = quantity * price
            total += subtotal

            cart_items.append({
                'product': product,
                'quantity': quantity,
                'price': price,
                'subtotal': subtotal
            })

    return render(request, 'store_detail.html', {
        'store': store,
        'inventory': inventory,
        'query': query,
        'cart_items': cart_items,
        'total': total
    })

@require_POST
def add_to_cart(request, store_id):
    store = get_object_or_404(Profile, id=store_id)
    product_id = request.POST.get('product_id')
    quantity = int(request.POST.get('quantity', 1))

    try:
        inventory_item = UserInventory.objects.get(
            user=store.user,
            product_id=product_id
        )
    except UserInventory.DoesNotExist:
        messages.error(request, "Product not found in store inventory.")
        return redirect('store_detail', store_id=store_id)

    # Get current cart
    cart = request.session.get('cart', {})

    # Calculate total quantity already in cart for this product + store
    existing_quantity = 0
    if product_id in cart and str(store_id) in cart[product_id]['stores']:
        existing_quantity = cart[product_id]['stores'][str(store_id)]['quantity']

    total_desired_quantity = existing_quantity + quantity

    if total_desired_quantity > inventory_item.quantity:
        messages.error(
            request,
            f"Only {inventory_item.quantity} units available. You already have {existing_quantity} in your cart."
        )
        return redirect('store_detail', store_id=store_id)

    # Add or update cart
    if product_id not in cart:
        cart[product_id] = {
            'stores': {
                str(store_id): {
                    'quantity': quantity,
                    'price': float(inventory_item.price)
                }
            }
        }
    else:
        if str(store_id) in cart[product_id]['stores']:
            cart[product_id]['stores'][str(store_id)]['quantity'] += quantity
        else:
            cart[product_id]['stores'][str(store_id)] = {
                'quantity': quantity,
                'price': float(inventory_item.price)
            }

    request.session['cart'] = cart
    messages.success(request, "Item added to cart.")
    return redirect('store_detail', store_id=store_id)

@require_POST
def remove_from_cart(request, store_id, product_id):
    cart = request.session.get('cart', {})
    
    if str(product_id) in cart and str(store_id) in cart[str(product_id)]['stores']:
        del cart[str(product_id)]['stores'][str(store_id)]
        if not cart[str(product_id)]['stores']:
            del cart[str(product_id)]
        request.session['cart'] = cart
        messages.success(request, "Item removed from cart")
    
    return redirect('store_detail', store_id=store_id)



def checkout(request, store_id):
    store = get_object_or_404(Profile, id=store_id)
    cart = request.session.get('cart', {})
    name = request.POST.get("full_name")
    email = request.POST.get("email")
    address = request.POST.get("delivery_address")
    details = request.POST.get("order_notes")
    phone = request.POST.get("phone")
    
    if not cart:
        messages.error(request, "Your cart is empty")
        return redirect('store_detail', store_id=store_id)
    
    # Prepare cart items with product details
    cart_items = []
    total = 0
    
    for product_id, item in cart.items():
        if str(store_id) in item.get('stores', {}):
            product = get_object_or_404(Product, id=product_id)
            quantity = item['stores'][str(store_id)]['quantity']
            price = item['stores'][str(store_id)]['price']
            subtotal = quantity * price
            total += subtotal
            
            cart_items.append({
                'product': product,
                'quantity': quantity,
                'price': price,
                'subtotal': subtotal
            })
    
    if request.method == 'POST':
        # Create order
        order = Order.objects.create(
            customer=name,
            email=email,
            phone=phone,
            address=address,
            details=details,
            store=store,
            total_amount=total,
            status='completed'
        )
        print(f"Order created: {order.id} for store {store.business_name}")
        # Check if order creation was successful
        
        # Create order items
        for item in cart_items:
            OrderItem.objects.create(
                order=order,
                product=item['product'],
                quantity=item['quantity'],
                price=item['price']
            )
        Sale.objects.create(
            user=request.user,
            product=item['product'],
            quantity=item['quantity'],
            price=item['price']
        )
         # ✅ Reduce inventory of the vendor/store
        try:
            inventory_item = UserInventory.objects.get(
                user=order.store.user,
                product=item['product']
            )
            inventory_item.quantity -= item['quantity']
            inventory_item.save()
        except UserInventory.DoesNotExist:
            messages.warning(request, f"{item['product'].name} not found in store inventory")
                    
        # Clear cart
        del request.session['cart']
        messages.success(request, "Order placed successfully!")
        # send_order_confirmation(
        #     customer_email=email,
        #     customer_name=name,
        #     customer_phone=phone,
        #     customer_message=details,
        #     customer_address=address,
        #     store_name=store.business_name,
        #     order_id=order.id
        # )
        return redirect('order_confirmation', order_id=order.id)
    
    return render(request, 'checkout.html', {
        'store': store,
        'cart_items': cart_items,
        'total': total
    })

def order_confirmation(request, order_id):
    order = get_object_or_404(Order, id=order_id)
    for item in order.items.all():
        print(f"Order Item: {item.product.name}, Quantity: {item.quantity}, Price: {item.price}")
    return render(request, 'order_confirmation.html', {'order': order})







# def send_order_confirmation(customer_email, customer_name, customer_phone, customer_message, customer_address, store_name,order_id):
#     """Send order confirmation email to customer."""
#     # Email configuration - should ideally come from Django settings
#     sender_email = 'princejetro123@gmail.com'
#     sender_password = "iatu bier ypec yeqq"  # Consider using environment variables
#     smtp_server = 'smtp.gmail.com'
#     smtp_port = 465
    
#     # Email content
#     subject = f"Order Confirmation - {store_name}"
    
#     # Create HTML email body
#     html_body = f"""
#     <html>
#     <head>
#         <style>
#             body {{ font-family: Arial, sans-serif; line-height: 1.6; }}
#             .header {{ color: #2c3e50; }}
#             .details {{ margin: 15px 0; }}
#             .footer {{ margin-top: 20px; font-size: 0.9em; color: #7f8c8d; }}
#         </style>
#     </head>
#     <body>
#         <div class="header">
#             <h2>Thank You For Your Order!</h2>
#             <p>Your order has been received successfully.</p>
#         </div>
        
#         <div class="details">
#             <h3>Order Details</h3>
#             <p><strong>Store Name:</strong> {store_name}</p>
#             <p><strong>Customer Name:</strong> {customer_name}</p>
#             <p><strong>Email:</strong> {customer_email}</p>
#             <p><strong>Phone:</strong> {customer_phone}</p>
#             <p><strong>Delivery Address:</strong> {customer_address}</p>
#             <p><strong>Your Notes:</strong> {customer_message or 'None provided'}</p>
#             <p><strong>Order ID:</strong> {order_id}</p>
#             <a href="http://127.0.0.1:8000/orders/{ order_id }/confirmation/">View Order Details</a>

#         </div>
        
#         <div class="footer">
#             <p>We'll process your order shortly and contact you if needed.</p>
#             <p>Thank you for shopping with us!</p>
#         </div>
#     </body>
#     </html>
#     """

#     # Create message container
#     message = MIMEMultipart('alternative')
#     message['From'] = sender_email
#     message['To'] = customer_email
#     message['Subject'] = subject

#     # Attach both HTML and plain text versions
#     text_body = f"""
#     Thank You For Your Order!
#     Your order has been received successfully.
    
#     Order Details:
#     Store Name: {store_name}
#     Customer Name: {customer_name}
#     Email: {customer_email}
#     Phone: {customer_phone}
#     Delivery Address: {customer_address}
#     Your Notes: {customer_message or 'None provided'}
#     Link: http://127.0.0.1:8000/orders/{order_id}/confirmation/
#     We'll process your order shortly. Thank you for shopping with us!
#     """
    
#     part1 = MIMEText(text_body, 'plain')
#     part2 = MIMEText(html_body, 'html')
    
#     message.attach(part1)
#     message.attach(part2)

#     # Send email
#     try:
#         context = ssl.create_default_context()
#         with smtplib.SMTP_SSL(smtp_server, smtp_port, context=context) as server:
#             server.login(sender_email, sender_password)
#             server.sendmail(sender_email, customer_email, message.as_string())
#         return True
#     except smtplib.SMTPAuthenticationError:
#         print("Error: Failed to authenticate with SMTP server")
#         return False
#     except smtplib.SMTPException as e:
#         print(f"SMTP error occurred: {e}")
#         return False
#     except Exception as e:
#         print(f"Unexpected error: {e}")
#         return False

@login_required
def pending_orders_view(request):
    profile = Profile.objects.get(user=request.user)
    status_filter = request.GET.get('status', 'pending')  # Default to 'pending'
    
    orders = Order.objects.filter(store=profile, status=status_filter).order_by('-created_at')

    return render(request, 'order_management.html', {
        'orders': orders,
        'status_filter': status_filter
    })

@login_required
def mark_order_completed(request, order_id):
    order = get_object_or_404(Order, id=order_id, store__user=request.user)

    if order.status != 'completed':
        for item in order.items.all():
            try:
                inventory_item = UserInventory.objects.get(
                    user=order.store.user,
                    product=item.product
                )

                if inventory_item.quantity < item.quantity:
                    messages.warning(request, f"⚠️ Not enough stock for '{item.product.name}' (available: {inventory_item.quantity}, needed: {item.quantity}). Cancel the order or contact the customer.")
                    return redirect('pending_orders')

                # Reduce inventory quantity
                inventory_item.quantity -= item.quantity
                inventory_item.save()

                # Record the sale
                Sale.objects.create(
                    user=order.store.user,  # This is the store owner
                    product=item.product,
                    quantity=item.quantity,
                    price=inventory_item.price  # or item.price if you prefer
                )

            except UserInventory.DoesNotExist:
                messages.warning(request, f"⚠️ Inventory record not found for '{item.product.name}'. Skipping.")
                continue

        order.status = 'completed'
        order.save()
        messages.success(request, f"✅ Order #{order.id} marked as completed and sales recorded.")
    else:
        messages.info(request, f"ℹ️ Order #{order.id} is already completed.")

    return redirect('pending_orders')


def mark_order_canceled(request, order_id):
    order = get_object_or_404(Order, id=order_id)
    order.status = 'cancelled'
    order.save()
    return redirect('pending_orders')

def send_order_made(customer_email, customer_name, customer_phone, customer_message, customer_address, store_name,order_id):
    """Send order confirmation email to customer."""
    # Email configuration - should ideally come from Django settings
    sender_email = 'princejetro123@gmail.com'
    sender_password = "iatu bier ypec yeqq"  # Consider using environment variables
    smtp_server = 'smtp.gmail.com'
    smtp_port = 465
    
    # Email content
    subject = f"Order Confirmation - {store_name}"
    
    # Create HTML email body
    html_body = f"""
    <html>
    <head>
        <style>
            body {{ font-family: Arial, sans-serif; line-height: 1.6; }}
            .header {{ color: #2c3e50; }}
            .details {{ margin: 15px 0; }}
            .footer {{ margin-top: 20px; font-size: 0.9em; color: #7f8c8d; }}
        </style>
    </head>
    <body>
        <div class="header">
            <h2>Thank You For Your Order!</h2>
            <p>Your order has been received successfully.</p>
        </div>
        
        <div class="details">
            <h3>Order Details</h3>
            <p><strong>Store Name:</strong> {store_name}</p>
            <p><strong>Customer Name:</strong> {customer_name}</p>
            <p><strong>Email:</strong> {customer_email}</p>
            <p><strong>Phone:</strong> {customer_phone}</p>
            <p><strong>Delivery Address:</strong> {customer_address}</p>
            <p><strong>Your Notes:</strong> {customer_message or 'None provided'}</p>
            <p><strong>Order ID:</strong> {order_id}</p>
            <a href="http://127.0.0.1:8000/orders/{ order_id }/confirmation/">View Order Details</a>

        </div>
        
        <div class="footer">
            <p>We'll process your order shortly and contact you if needed.</p>
            <p>Thank you for shopping with us!</p>
        </div>
    </body>
    </html>
    """

    # Create message container
    message = MIMEMultipart('alternative')
    message['From'] = sender_email
    message['To'] = customer_email
    message['Subject'] = subject

    # Attach both HTML and plain text versions
    text_body = f"""
    Thank You For Your Order!
    Your order has been received successfully.
    
    Order Details:
    Store Name: {store_name}
    Customer Name: {customer_name}
    Email: {customer_email}
    Phone: {customer_phone}
    Delivery Address: {customer_address}
    Your Notes: {customer_message or 'None provided'}
    Link: http://127.0.0.1:8000/orders/{order_id}/confirmation/
    We'll process your order shortly. Thank you for shopping with us!
    """
    
    part1 = MIMEText(text_body, 'plain')
    part2 = MIMEText(html_body, 'html')
    
    message.attach(part1)
    message.attach(part2)

    # Send email
    try:
        context = ssl.create_default_context()
        with smtplib.SMTP_SSL(smtp_server, smtp_port, context=context) as server:
            server.login(sender_email, sender_password)
            server.sendmail(sender_email, customer_email, message.as_string())
        return True
    except smtplib.SMTPAuthenticationError:
        print("Error: Failed to authenticate with SMTP server")
        return False
    except smtplib.SMTPException as e:
        print(f"SMTP error occurred: {e}")
        return False
    except Exception as e:
        print(f"Unexpected error: {e}")
        return False
    




def checkout_basket(request, store_id):
    store = get_object_or_404(Profile, id=store_id)
    cart = request.session.get('cart', {})
    print("CART:", cart)

    name = request.POST.get("full_name")
    email = request.POST.get("email")
    address = request.POST.get("delivery_address")
    details = request.POST.get("order_notes")
    phone = request.POST.get("phone")

    if not cart:
        messages.error(request, "Your cart is empty")
        return redirect('store_detail', store_id=store_id)

    cart_items = []
    total = 0

    # ✅ Only ONE for-loop
    for barcode, item in cart.items():
        product_id = item.get('product_id')
        product = get_object_or_404(Product, id=product_id)

        quantity = item.get('quantity', 1)
        price = item.get('price', 0.00)
        subtotal = quantity * price
        total += subtotal

        cart_items.append({
            'product': product,
            'quantity': quantity,
            'price': price,
            'subtotal': subtotal
        })

    # ✅ Create order if it's a POST
    if request.method == 'POST':
        order = Order.objects.create(
            customer=name,
            email=email,
            phone=phone,
            address=address,
            details=details,
            store=store,
            total_amount=total,
            status='completed'
        )

        # Determine whose inventory to reduce (owner for managers/sales reps)
        profile = getattr(request.user, 'profile', None)
        inventory_user = store.user
        if profile and profile.role != "owner":
            owner_profile = Profile.objects.filter(business_name=profile.business_name, role="owner").first()
            if owner_profile:
                inventory_user = owner_profile.user

        for item in cart_items:
            OrderItem.objects.create(
                order=order,
                product=item['product'],
                quantity=item['quantity'],
                price=item['price']
            )
            # Create Sale entry (record for owner if not owner)
            sale_user = request.user
            if profile and profile.role != "owner":
                owner_profile = Profile.objects.filter(business_name=profile.business_name, role="owner").first()
                if owner_profile:
                    sale_user = owner_profile.user
            Sale.objects.create(
                user=sale_user,
                product=item['product'],
                quantity=item['quantity'],
                price=item['price']
            )
            # Reduce inventory of the vendor/store (owner if not owner)
            try:
                inventory_item = UserInventory.objects.get(
                    user=inventory_user,
                    product=item['product']
                )
                inventory_item.quantity -= item['quantity']
                inventory_item.save()
            except UserInventory.DoesNotExist:
                messages.warning(request, f"{item['product'].name} not found in store inventory")

        # Clear cart
        del request.session['cart']
        messages.success(request, "Order placed successfully!")

        # # Send confirmation email/message
        # send_order_confirmation(
        #     customer_email=email,
        #     customer_name=name,
        #     customer_phone=phone,
        #     customer_message=details,
        #     customer_address=address,
        #     store_name=store.business_name,
        #     order_id=order.id
        # )

        return redirect('order_confirmation', order_id=order.id)

    return render(request, 'checkout.html', {
        'store': store,
        'cart_items': cart_items,
        'total': total
    })


@login_required
def barcode_generator(request):
    random_barcode = generate_random_barcode()
    profile = getattr(request.user, 'profile', None)
    target_user = request.user
    if profile and profile.role != "owner":
        owner_profile = Profile.objects.filter(business_name=profile.business_name, role="owner").first()
        if owner_profile:
            target_user = owner_profile.user
    products = UserInventory.objects.filter(user=target_user).order_by("product__name")
    print(f"Generated random barcode: {random_barcode}")
    return render(request, 'barcode_generator.html', {
        'random_barcode': random_barcode,
        'products': products,
    })

def barcode_image(request, barcode):
    user = request.user
    # Check ownership: barcode must match a product belonging to current user's UserInventory
    user_products = UserInventory.objects.filter(user=user, product__barcode=barcode)
    if not user_products.exists():
        # If manager/salesrep, allow if their owner's inventory contains it
        profile = getattr(user, 'profile', None)
        if profile and profile.role != "owner":
            owner_profile = Profile.objects.filter(business_name=profile.business_name, role="owner").first()
            if not owner_profile:
                raise Http404()
            owner_products = UserInventory.objects.filter(user=owner_profile.user, product__barcode=barcode)
            if not owner_products.exists():
                raise Http404()
        else:
            raise Http404()
    url = f"https://barcode.tec-it.com/barcode.ashx?data={barcode}&code=Code128&translate-esc=on"
    return render(request, 'barcode_image.html', {'barcode_url': url, 'barcode': barcode})




@login_required
def profile_manager(request):
    user_form = UserUpdateForm(instance=request.user)
    profile_form = ProfileUpdateForm(instance=request.user.profile)
    if request.method == 'POST':
        user_form = UserUpdateForm(request.POST, instance=request.user)
        profile_form = ProfileUpdateForm(request.POST, instance=request.user.profile)
        if user_form.is_valid() and profile_form.is_valid():
            user_form.save()
            profile_form.save()
            messages.success(request, 'Profile updated successfully!')
            return redirect('profile_manager')
    return render(request, 'profile_manager.html', {'user_form': user_form, 'profile_form': profile_form})

@login_required
def change_password(request):
    if request.method == 'POST':
        form = PasswordChangeForm(request.user, request.POST)
        if form.is_valid():
            user = form.save()
            update_session_auth_hash(request, user)
            messages.success(request, 'Your password was successfully updated!')
            return redirect('profile_manager')
        else:
            messages.error(request, 'Please correct the error below.')
    else:
        form = PasswordChangeForm(request.user)
    return render(request, 'change_password.html', {'form': form})

