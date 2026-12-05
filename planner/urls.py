from django.urls import path
from . import views

urlpatterns = [
    path('', views.dashboard_view, name='dashboard'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('shift/<int:shift_id>/signup/', views.signup_shift_view, name='signup_shift'),
    path('shift/<int:shift_id>/withdraw/', views.withdraw_shift_view, name='withdraw_shift'),
    path('shift/<int:shift_id>/capacity/', views.update_capacity_view, name='update_capacity'),
    path('announcement/create/', views.create_announcement_view, name='create_announcement'),
    path('attendance/<int:signup_id>/', views.mark_attendance_view, name='mark_attendance'),
    path('api/live-status/', views.live_status_api, name='live_status_api'),
]