from django.urls import path
from . import views

urlpatterns = [
    path('', views.home, name='home'),
    path('sell/', views.point_of_sale, name='point_of_sale'),
    path('inventory/', views.inventory, name='inventory'),
    path('register/', views.register, name='register'),
    path('login/', views.user_login, name='login'),
    path('accounts/login/', views.user_login, name='login'),
    path('sales/', views.sales_history, name='sales_history'),
    path('create-product/', views.create_product, name='create_product'),
    path('create-product-without-barcode/', views.create_product_without_barcode, name='create_product_without_barcode'),
    path('auto_add_product/', views.auto_add_product, name='auto_add_product'),
    path('sales/history/', views.sales_history, name='sales_history'),
    path('sales/export/', views.export_sales, name='export_sales'),
    path('sales/charts/', views.sales_chart, name='sales_charts'),
    path('logout/', views.logout_view, name='logout'),
    path('stores/', views.store_list, name='store_list'),
    path('stores/<int:store_id>/', views.store_detail, name='store_detail'),
    path('stores/<int:store_id>/', views.store_detail, name='store_detail'),
    path('stores/<int:store_id>/add-to-cart/', views.add_to_cart, name='add_to_cart'),
    path('stores/<int:store_id>/remove-from-cart/<int:product_id>/', views.remove_from_cart, name='remove_from_cart'),
    path('stores/<int:store_id>/checkout/', views.checkout, name='checkout'),
    path('checkout-basket/<int:store_id>', views.checkout_basket, name='checkout_basket'),
    path('orders/<int:order_id>/confirmation/', views.order_confirmation, name='order_confirmation'),
    path('orders/pending/', views.pending_orders_view, name='pending_orders'),
    path('orders/complete/<int:order_id>/', views.mark_order_completed, name='mark_order_completed'),
    path('orders/cancel/<int:order_id>/', views.mark_order_canceled, name='mark_order_canceled'),
    path('barcode-generator/', views.barcode_generator, name='barcode_generator'),
    path('barcode-image/<str:barcode>/', views.barcode_image, name='barcode_image'),
    path('profile/', views.profile_manager, name='profile_manager'),
    path('change-password/', views.change_password, name='change_password'),


]
