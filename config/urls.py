
from garage.views import (add_work_order_task,create_customer,create_vehicle,create_work_order,
    edit_work_order_diagnosis,work_order_list,add_work_order_part,)
from django.contrib import admin
from django.urls import path
from garage import views
from django.conf import settings
from django.conf.urls.static import static


urlpatterns = [
    path("users/", views.user_list, name="user_list"),
    path("users/<int:user_id>/delete/", views.delete_user, name="delete_user"),
    path("users/<int:user_id>/edit/", views.edit_user, name="edit_user"),

    path("service-templates/tasks/<int:template_task_id>/parts/add/", views.add_service_template_part, name="add_service_template_part"),
    path("service-templates/<int:template_id>/", views.service_template_detail, name="service_template_detail"),
    path("service-templates/", views.service_template_list, name="service_template_list"),
    path("service-templates/new/", views.create_service_template, name="create_service_template"),

    path("vehicles/<int:vehicle_id>/history/", views.vehicle_history, name="vehicle_history"),

    path("", views.home, name="home"),
    path("admin/", admin.site.urls),

    path("customers/new/", create_customer, name="create_customer"),
    path("vehicles/new/", create_vehicle, name="create_vehicle"),
    path("work-orders/new/", create_work_order, name="create_work_order"),
    path("work-orders/<int:work_order_id>/diagnosis/", edit_work_order_diagnosis, name="edit_work_order_diagnosis"),
    path("work-orders/", work_order_list, name="work_order_list"),
    path("work-orders/<int:work_order_id>/tasks/new/", add_work_order_task, name="add_work_order_task"),
    path("work-orders/<int:work_order_id>/parts/new/", add_work_order_part, name="add_work_order_part"),

    path("work-orders/<int:work_order_id>/labor/", views.add_labor_entry, name="add_labor_entry"),
    path("work-orders/<int:work_order_id>/financial/", views.work_order_financial_summary, name="work_order_financial_summary"),
    path("work-orders/<int:work_order_id>/complete/", views.complete_work_order, name="complete_work_order"),
    path("work-orders/<int:work_order_id>/cancel/", views.cancel_work_order, name="cancel_work_order"),
    path("work-orders/<int:work_order_id>/", views.view_work_order, name="view_work_order"),
    path("work-orders/<int:work_order_id>/photos/upload/",views.upload_work_order_photo,name="upload_work_order_photo"),

    path("parts/import/", views.import_parts_csv, name="import_parts_csv"),

    path("login/", views.user_login, name="user_login"),
    path("logout/", views.user_logout, name="user_logout"),
    path("receptionists/create/", views.create_receptionist, name="create_receptionist"),
    path("mechanics/create/", views.create_mechanic, name="create_mechanic"),

    path("settings/",views.workshop_settings_view,name="workshop_settings"),
]

if settings.DEBUG:
    urlpatterns += static(
        settings.MEDIA_URL,
        document_root=settings.MEDIA_ROOT
    )