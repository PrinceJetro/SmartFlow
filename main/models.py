from django.contrib.auth.models import User
from django.utils import timezone
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver

class Profile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    business_name = models.CharField(max_length=100)
    address = models.CharField(null=True, max_length=200)
    city = models.CharField(null=True, max_length=100)
    state = models.CharField(null=True, max_length=100)
    country = models.CharField(null=True, max_length=100)
    phone = models.CharField(null=True, max_length=20)
    is_active = models.BooleanField(default=True)
    store_description = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, null=True)

    ROLE_CHOICES = [
        ("owner", "Owner"),
        ("manager", "Business Manager"),
        ("sales_rep", "Sales Rep"),
    ]
    PERMISSION_CHOICES = [
        ("read", "Read"),
        ("write", "Write"),
        ("none", "None"),
    ]
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default="sales_rep")
    permission = models.CharField(max_length=10, choices=PERMISSION_CHOICES, default="read")


    def __str__(self):
        return f"{self.business_name} - {self.address}, {self.city}"

    def __str__(self):
        return self.business_name

@receiver(post_save, sender=User)
def create_user_profile(sender, instance, created, **kwargs):
    if created:
        Profile.objects.create(user=instance)

@receiver(post_save, sender=User)
def save_user_profile(sender, instance, **kwargs):
    instance.profile.save()




# Shared product definition
class Product(models.Model):
    name = models.CharField(max_length=100)
    barcode = models.CharField(max_length=50)
    sku = models.CharField(max_length=5, blank=True, null=True)

    def __str__(self):
        return self.name

# Per-user inventory record
class UserInventory(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    quantity = models.IntegerField(default=0)
    price = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, blank=True, null=True)
    min_stock_level = models.IntegerField(default=5)
    last_updated = models.DateTimeField(auto_now=True)
    expiration_date = models.DateField(null=True, blank=True)

    def is_low_stock(self, user):
        from retailer.models import UserInventory
        inventory = UserInventory.objects.filter(user=user, product=self).first()
        return inventory and inventory.quantity <= self.min_stock_level

    def __str__(self):
        return f"{self.product.name} - {self.user.username} (Stock: {self.quantity})"
    


class Sale(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    product = models.ForeignKey('Product', on_delete=models.CASCADE)
    quantity = models.PositiveIntegerField(default=1)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    timestamp = models.DateTimeField(default=timezone.now)

    def total(self):
        return self.quantity * self.price

    def __str__(self):
        return f"{self.product.name} x{self.quantity} sold by {self.user.username}"

class Order(models.Model):
    customer = models.CharField(max_length=50, blank=True, null=True)
    email = models.CharField(max_length=100, null=True)
    phone = models.CharField(max_length=100, null=True)
    address = models.CharField(max_length=50, null=True, blank=True)
    details = models.CharField(max_length=1000, null=True, blank=True)
    store = models.ForeignKey(Profile, on_delete=models.CASCADE)
    total_amount = models.DecimalField(max_digits=10, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=20, choices=[
        ('pending', 'Pending'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled')
    ], default='pending')
    
    def __str__(self):
        return f"Order #{self.id} - {self.store.business_name}"

class OrderItem(models.Model):
    order = models.ForeignKey(Order, related_name='items', on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    quantity = models.PositiveIntegerField()
    price = models.DecimalField(max_digits=10, decimal_places=2)
    
    def __str__(self):
        return f"{self.quantity} x {self.product.name}"
    