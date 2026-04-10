from django import forms
from django.contrib.auth.models import User
from django.contrib.auth.forms import UserCreationForm
from .models import Profile

class RetailerSignUpForm(UserCreationForm):
    business_name = forms.CharField(max_length=100, required=True)
    address = forms.CharField(max_length=200, required=True)
    city = forms.CharField(max_length=100, required=True)
    state = forms.CharField(max_length=100, required=True)
    country = forms.CharField(max_length=100, required=True)
    phone = forms.CharField(max_length=20, required=True)
    store_description = forms.CharField(widget=forms.Textarea, required=False)

    class Meta:
        model = User
        fields = ['username', 'email', 'business_name', 'address', 'city', 'state', 'country', 'phone', 'store_description', 'password1', 'password2', ]

class RetailerLoginForm(UserCreationForm):

    class Meta:
        model = User
        fields = ('username','password')

class ProfileUpdateForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = [
            'business_name', 'address', 'city', 'state', 'country', 'phone', 'store_description'
        ]

class UserUpdateForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ['username', 'email']

from django.contrib.auth.forms import PasswordChangeForm

