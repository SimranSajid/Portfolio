from django.urls import path
from . import views

urlpatterns = [
    path('test/', views.test_api, name='test_api'),
    path('chat/', views.chat_api, name='chat_api'),
]