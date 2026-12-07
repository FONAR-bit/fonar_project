from django.urls import path
from . import views

app_name = 'presupuesto'
urlpatterns = [
    path('', views.inicio, name='inicio'),
    path('conceptos/', views.configuracion, {'seccion': 'conceptos'}, name='conceptos'),
    path('detalles/', views.configuracion, {'seccion': 'detalles'}, name='detalles'),
    path('detalle/nuevo/', views.detalle, name='detalle_nuevo'),
    path('detalle/<int:pk>/', views.detalle, name='detalle_editar'),
    path('deudas/', views.configuracion, {'seccion': 'deudas'}, name='deudas'),
    path('planes/', views.configuracion, {'seccion': 'planes'}, name='planes'),
    path('plan/<int:pk>/', views.planificar, name='plan_editar'),
    path('concepto/nuevo/', views.concepto, name='concepto_nuevo'),
    path('concepto/<int:pk>/', views.concepto, name='concepto_editar'),
    path('planificar/', views.planificar, name='planificar'),
    path('movimiento/nuevo/', views.movimiento, name='movimiento_nuevo'),
    path('movimiento/<int:pk>/', views.movimiento, name='movimiento_editar'),
    path('deuda/nueva/', views.deuda, name='deuda_nueva'),
    path('deuda/<int:pk>/', views.deuda, name='deuda_editar'),
    path('eliminar/<str:tipo>/<int:pk>/', views.eliminar, name='eliminar'),
]
