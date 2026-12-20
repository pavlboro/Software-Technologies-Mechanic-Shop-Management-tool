
import csv
import io
import os
from django import forms
from django.conf import settings
from decimal import Decimal, InvalidOperation
from django.shortcuts import (render,redirect,get_object_or_404,)
from django.utils import timezone
from django.http import HttpResponseForbidden
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction, connection
from django.db.models import Q, Prefetch
from django.core.files.storage import default_storage
from django.core.files.base import ContentFile
from django.core.mail import send_mail
from django.utils.timezone import now
from .models import (WorkOrders,WorkOrderTasks,Parts,WorkOrderParts,LaborEntries,Vehicles,
    ServiceTemplates,ServiceTemplateTasks,ServiceTemplateParts,AppUsers,CsvImportBatches,
    WorkOrderPhotos,WorkshopSettings,WorkOrderMechanics,Appointments,EmailNotifications,PartCompatibility,
    Customers,DocumentSequences)
from .forms import (WorkOrderForm,CustomerForm,VehicleForm,WorkOrderTaskForm,WorkOrderDiagnosisForm,
    WorkOrderPartForm,PartsImportForm,LaborEntryForm,MechanicForm,WorkOrderCompletionForm,WorkOrderCancellationForm,
    ReceptionistForm,ServiceTemplateForm,ServiceTemplateTaskForm,ServiceTemplatePartForm,AppUserEditForm,
    WorkOrderPhotoForm,WorkshopSettingsForm,AppointmentForm,EmailNotificationForm,PartCompatibilityForm,)

def workshop_settings_view(request):
    if (
        not request.user.is_authenticated
        or request.user.role != "OWNER"
    ):
        return HttpResponseForbidden(
            "Δεν έχεις δικαίωμα πρόσβασης στις ρυθμίσεις συνεργείου."
        )

    settings = get_object_or_404(
        WorkshopSettings,
        settings_id=1
    )

    if request.method == "POST":
        form = WorkshopSettingsForm(
            request.POST,
            instance=settings
        )

        if form.is_valid():
            workshop_settings = form.save(commit=False)
            workshop_settings.updated_by = request.user
            workshop_settings.updated_at = timezone.now()
            workshop_settings.save()

            messages.success(
                request,
                "Οι ρυθμίσεις συνεργείου αποθηκεύτηκαν επιτυχώς."
            )

            return redirect("workshop_settings")

    else:
        form = WorkshopSettingsForm(instance=settings)

    return render(
        request,
        "garage/workshop_settings.html",
        {
            "form": form,
            "workshop_settings": settings,
        }
    )

def work_order_financial_summary(request, work_order_id):
    if (
        not request.user.is_authenticated
        or request.user.role not in ["OWNER", "RECEPTIONIST"]
    ):
        return HttpResponseForbidden(
            "Δεν έχεις δικαίωμα πρόσβασης στην οικονομική σύνοψη."
        )
    work_order = get_object_or_404(
        WorkOrders,
        work_order_id=work_order_id
    )

    labor_entries = LaborEntries.objects.filter(
        work_order=work_order
    ).select_related(
        'mechanic',
        'work_order_task'
    )

    parts = WorkOrderParts.objects.filter(
        work_order=work_order
    ).select_related(
        'part',
        'work_order_task'
    )

    labor_rows = [
        {
            'entry': entry,
            'line_total': (
                entry.hours *
                (entry.hourly_rate or Decimal('0.00'))
            ).quantize(Decimal('0.01'))
        }
        for entry in labor_entries
    ]

    part_rows = [
        {
            'item': item,
            'line_total': (
                item.quantity * item.unit_price_snapshot
            ).quantize(Decimal('0.01'))
        }
        for item in parts
    ]

    labor_total = sum(
        (row['line_total'] for row in labor_rows),
        Decimal('0.00')
    )

    parts_total = sum(
        (row['line_total'] for row in part_rows),
        Decimal('0.00')
    )

    subtotal = labor_total + parts_total

    vat_rate = work_order.vat_rate_snapshot or Decimal('0.0000')
    vat_percentage = vat_rate * 100
    vat_amount = subtotal * vat_rate

    # Στρογγυλοποίηση στα δύο δεκαδικά
    labor_total = labor_total.quantize(Decimal('0.01'))
    parts_total = parts_total.quantize(Decimal('0.01'))
    subtotal = subtotal.quantize(Decimal('0.01'))
    vat_amount = vat_amount.quantize(Decimal('0.01'))
    grand_total = (subtotal + vat_amount).quantize(Decimal('0.01'))

    return render(
        request,
        'garage/work_order_financial_summary.html',
        {
            'work_order': work_order,
            'labor_entries': labor_entries,
            'parts': parts,
            'labor_rows': labor_rows,
            'part_rows': part_rows,
            'labor_total': labor_total,
            'parts_total': parts_total,
            'subtotal': subtotal,
            'vat_rate': vat_rate,
            'vat_amount': vat_amount,
            'grand_total': grand_total,
            'vat_percentage': vat_percentage,
        }
    )



def create_mechanic(request):
    if not request.user.is_authenticated or request.user.role != "OWNER":
        return HttpResponseForbidden(
            "Δεν έχεις δικαίωμα δημιουργίας μηχανικών."
        )

    if request.method == "POST":
        form = MechanicForm(request.POST)

        if form.is_valid():
            form.save()
            return redirect("create_mechanic")
    else:
        form = MechanicForm()

    return render(
        request,
        "garage/mechanic_form.html",
        {"form": form}
    )

def create_receptionist(request):
    if not request.user.is_authenticated or request.user.role != "OWNER":
        return HttpResponseForbidden(
            "Δεν έχεις δικαίωμα δημιουργίας γραμματείας."
        )

    if request.method == "POST":
        form = ReceptionistForm(request.POST)

        if form.is_valid():
            form.save()
            return redirect("create_receptionist")
    else:
        form = ReceptionistForm()

    return render(
        request,
        "garage/receptionist_form.html",
        {"form": form}
    )





def add_labor_entry(request, work_order_id):
    if not request.user.is_authenticated:
        return redirect("user_login")

    if request.user.role not in ["OWNER", "RECEPTIONIST", "MECHANIC"]:
        return HttpResponseForbidden(
            "Δεν έχεις δικαίωμα καταχώρισης εργατοωρών."
        )

    work_order = get_object_or_404(
        WorkOrders,
        work_order_id=work_order_id
    )

    if work_order.status != "PENDING":
        return redirect("work_order_list")

    is_mechanic = request.user.role == "MECHANIC"
    is_owner = request.user.role == "OWNER"

    # Ο μηχανικός πρέπει να έχει τουλάχιστον μία εργασία
    # ανατεθειμένη στο συγκεκριμένο δελτίο.
    if is_mechanic:
        has_assignment = WorkOrderTasks.objects.filter(
            work_order=work_order,
            mechanic=request.user
        ).exists()

        if not has_assignment:
            return HttpResponseForbidden(
                "Δεν έχεις δικαίωμα καταχώρισης σε αυτό το δελτίο."
            )

    # Για γραμματεία και μηχανικό απαιτείται έγκυρο snapshot.
    # Ο OWNER μπορεί να ορίσει τη χρέωση στην καταχώριση.
    if not is_owner and (
        work_order.hourly_rate_snapshot is None
        or work_order.hourly_rate_snapshot <= 0
    ):
        messages.error(
            request,
            "Το δελτίο δεν διαθέτει έγκυρη αποθηκευμένη ωριαία χρέωση."
        )
        return redirect(
            "view_work_order",
            work_order_id=work_order_id
        )

    if request.method == "POST":
        form = LaborEntryForm(
            request.POST,
            work_order=work_order,
            user=request.user
        )

        if form.is_valid():
            labor_entry = form.save(commit=False)

            labor_entry.work_order = work_order
            labor_entry.created_at = timezone.now()

            # Ο OWNER ορίζει την ωριαία χρέωση.
            # Οι υπόλοιποι χρησιμοποιούν το snapshot του δελτίου.
            if is_owner:
                labor_entry.hourly_rate = form.cleaned_data["hourly_rate"]
            else:
                labor_entry.hourly_rate = work_order.hourly_rate_snapshot

            # Ο μηχανικός καταχωρίζει μόνο τη δική του εργασία.
            if is_mechanic:
                labor_entry.mechanic = request.user

            # Διατήρηση ονόματος μηχανικού για το ιστορικό.
            if labor_entry.mechanic:
                labor_entry.mechanic_name_snapshot = (
                    labor_entry.mechanic.full_name
                )

            labor_entry.save()

            return redirect(
                "add_labor_entry",
                work_order_id=work_order_id
            )

    else:
        form = LaborEntryForm(
            work_order=work_order,
            user=request.user
        )

    labor_entries = LaborEntries.objects.filter(
        work_order=work_order
    ).select_related(
        "mechanic",
        "work_order_task"
    )

    if is_mechanic:
        labor_entries = labor_entries.filter(
            mechanic=request.user
        )

    return render(
        request,
        "garage/labor_entry_form.html",
        {
            "form": form,
            "work_order": work_order,
            "labor_entries": labor_entries,
            "is_mechanic": is_mechanic,
        }
    )




def add_work_order_task(request, work_order_id):
    if not request.user.is_authenticated:
        return redirect("user_login")

    role = request.user.role
    is_mechanic = role == "MECHANIC"

    if role not in ["OWNER", "RECEPTIONIST", "MECHANIC"]:
        return HttpResponseForbidden(
            "Δεν έχεις δικαίωμα προσθήκης εργασιών."
        )

    work_order = get_object_or_404(
        WorkOrders,
        work_order_id=work_order_id
    )

    if work_order.status != "PENDING":
        return HttpResponseForbidden(
            "Το δελτίο εργασίας δεν είναι πλέον εκκρεμές."
        )

    if is_mechanic:
        is_participant = WorkOrderMechanics.objects.filter(
            work_order=work_order,
            mechanic=request.user
        ).exists()

        if not is_participant:
            return HttpResponseForbidden(
                "Πρέπει πρώτα να δηλώσεις συμμετοχή στο δελτίο."
            )

    if request.method == "POST":
        form = WorkOrderTaskForm(request.POST)
    else:
        form = WorkOrderTaskForm()

    # Ο μηχανικός δεν επιλέγει τεχνικό.
    # Η εργασία ανατίθεται υποχρεωτικά στον ίδιο.
    if is_mechanic:
        form.fields["mechanic"].widget = forms.HiddenInput()
        form.fields["mechanic"].initial = request.user.user_id

    if request.method == "POST" and form.is_valid():
        task = form.save(commit=False)

        task.work_order = work_order
        task.status = "PENDING"
        task.created_at = timezone.now()
        task.updated_at = timezone.now()

        if is_mechanic:
            task.mechanic = request.user

        if task.mechanic:
            task.mechanic_name_snapshot = (
                task.mechanic.full_name
            )

        task.save()

        return redirect(
            "view_work_order",
            work_order_id=work_order_id
        )

    tasks = WorkOrderTasks.objects.filter(
        work_order=work_order
    ).select_related("mechanic")

    return render(
        request,
        "garage/work_order_task_form.html",
        {
            "form": form,
            "work_order": work_order,
            "tasks": tasks,
        }
    )


def create_customer(request):
    if (
        not request.user.is_authenticated
        or request.user.role not in ["OWNER", "RECEPTIONIST"]
    ):
        return HttpResponseForbidden(
            "Δεν έχεις δικαίωμα δημιουργίας πελατών."
        )

    if request.method == "POST":
        form = CustomerForm(request.POST)

        if form.is_valid():
            customer = form.save(commit=False)
            now = timezone.now()
            customer.created_at = now
            customer.updated_at = now
            customer.save()
            return redirect("create_customer")
    else:
        form = CustomerForm()

    return render(request, "garage/customer_form.html", {"form": form})

def edit_customer(request, customer_id):
    if not request.user.is_authenticated:
        return redirect("user_login")

    if request.user.role not in ["OWNER", "RECEPTIONIST"]:
        return HttpResponseForbidden(
            "Δεν έχεις δικαίωμα επεξεργασίας πελατών."
        )

    customer = get_object_or_404(
        Customers,
        customer_id=customer_id
    )

    if request.method == "POST":
        form = CustomerForm(
            request.POST,
            instance=customer
        )

        if form.is_valid():
            customer = form.save(commit=False)
            customer.updated_at = timezone.now()
            customer.save()

            return redirect("customer_list")

    else:
        form = CustomerForm(instance=customer)

    return render(
        request,
        "garage/customer_form.html",
        {
            "form": form,
            "editing": True,
            "customer": customer,
        }
    )


def create_vehicle(request):
    if (
        not request.user.is_authenticated
        or request.user.role not in ["OWNER", "RECEPTIONIST"]
    ):
        return HttpResponseForbidden(
            "Δεν έχεις δικαίωμα δημιουργίας οχημάτων."
        )

    if request.method == "POST":
        form = VehicleForm(request.POST)

        if form.is_valid():
            vehicle = form.save(commit=False)
            now = timezone.now()
            vehicle.created_at = now
            vehicle.updated_at = now
            vehicle.save()
            return redirect("create_vehicle")
    else:
        form = VehicleForm()

    return render(request, "garage/vehicle_form.html", {"form": form})

def edit_vehicle(request, vehicle_id):
    if not request.user.is_authenticated:
        return redirect("user_login")

    if request.user.role not in ["OWNER", "RECEPTIONIST"]:
        return HttpResponseForbidden(
            "Δεν έχεις δικαίωμα επεξεργασίας οχημάτων."
        )

    vehicle = get_object_or_404(
        Vehicles,
        vehicle_id=vehicle_id
    )

    if request.method == "POST":
        form = VehicleForm(
            request.POST,
            instance=vehicle
        )

        if form.is_valid():
            vehicle = form.save(commit=False)
            vehicle.updated_at = timezone.now()
            vehicle.save()

            return redirect("vehicle_list")

    else:
        form = VehicleForm(instance=vehicle)

    return render(
        request,
        "garage/vehicle_form.html",
        {
            "form": form,
            "editing": True,
            "vehicle": vehicle,
        }
    )


def create_work_order(request):
    if (
        not request.user.is_authenticated
        or request.user.role not in ["OWNER", "RECEPTIONIST"]
    ):
        return HttpResponseForbidden(
            "Δεν έχεις δικαίωμα δημιουργίας δελτίων εργασίας."
        )

    if request.method == "POST":
        form = WorkOrderForm(request.POST)

        photo_form = WorkOrderPhotoForm(
            request.POST,
            request.FILES
        )

        # Η φωτογραφία είναι προαιρετική.
        photo_form.fields["photo"].required = False

        photo = request.FILES.get("photo")

        form_valid = form.is_valid()
        photo_valid = True

        if photo:
            photo_valid = photo_form.is_valid()

        if form_valid and photo_valid:

            # Ανάκτηση των τρεχουσών ρυθμίσεων συνεργείου.
            workshop_settings = get_object_or_404(
                WorkshopSettings,
                settings_id=1
            )

            # Δεν επιτρέπεται δημιουργία δελτίου
            # χωρίς θετική ωριαία χρέωση.
            if workshop_settings.hourly_rate <= 0:
                messages.error(
                    request,
                    "Πρέπει πρώτα να ορίσετε θετική ωριαία "
                    "χρέωση στις ρυθμίσεις συνεργείου."
                )

                return render(
                    request,
                    "garage/work_order_form.html",
                    {
                        "form": form,
                        "photo_form": photo_form,
                    }
                )

            work_order = form.save(commit=False)

            now = timezone.now()

            work_order.status = "PENDING"
            work_order.entry_date = now
            work_order.created_at = now
            work_order.updated_at = now
            work_order.opened_by = request.user

            # Αποθήκευση αντιγράφων των οικονομικών ρυθμίσεων.
            work_order.hourly_rate_snapshot = (
                workshop_settings.hourly_rate
            )
            work_order.vat_rate_snapshot = (
                workshop_settings.vat_rate
            )

            work_order.save()

            # Αποθήκευση προαιρετικής φωτογραφίας.
            if photo:
                photo_category = photo_form.cleaned_data[
                    "photo_category"
                ]
                caption = photo_form.cleaned_data["caption"]

                extension = os.path.splitext(photo.name)[1].lower()

                filename = (
                    f"work_orders/{work_order.work_order_id}/"
                    f"{timezone.now().strftime('%Y%m%d%H%M%S%f')}"
                    f"{extension}"
                )

                saved_path = default_storage.save(
                    filename,
                    ContentFile(photo.read())
                )

                WorkOrderPhotos.objects.create(
                    work_order=work_order,
                    uploaded_by=request.user,
                    photo_url=saved_path,
                    photo_category=photo_category,
                    caption=caption or None,
                    uploaded_at=timezone.now()
                )

            return redirect(
                "view_work_order",
                work_order_id=work_order.work_order_id
            )

    else:
        form = WorkOrderForm()
        photo_form = WorkOrderPhotoForm()

        # Δεν απαιτείται επιλογή φωτογραφίας.
        photo_form.fields["photo"].required = False

    return render(
        request,
        "garage/work_order_form.html",
        {
            "form": form,
            "photo_form": photo_form,
        }
    )



def edit_work_order_diagnosis(request, work_order_id):
    if not request.user.is_authenticated:
        return redirect("user_login")

    work_order = get_object_or_404(
        WorkOrders,
        work_order_id=work_order_id,
    )

    can_edit = work_order.status == "PENDING"

    if request.method == "POST" and can_edit:
        form = WorkOrderDiagnosisForm(
            request.POST,
            instance=work_order
        )

        if form.is_valid():
            work_order = form.save(commit=False)
            work_order.updated_at = timezone.now()
            work_order.save()

            return redirect(
                "edit_work_order_diagnosis",
                work_order_id=work_order.work_order_id,
            )
    else:
        form = WorkOrderDiagnosisForm(instance=work_order)

    if not can_edit:
        for field in form.fields.values():
            field.disabled = True

    tasks = WorkOrderTasks.objects.filter(
        work_order=work_order
    )

    return render(
        request,
        "garage/work_order_diagnosis_form.html",
        {
            "form": form,
            "work_order": work_order,
            "tasks": tasks,
            "can_edit": can_edit,
        },
    )




def work_order_list(request):
    if not request.user.is_authenticated:
        return redirect("user_login")

    # Βασικό queryset
    if request.user.role == "MECHANIC":
        assigned_work_order_ids = WorkOrderTasks.objects.filter(
            mechanic=request.user
        ).values_list(
            "work_order_id",
            flat=True
        ).distinct()

        work_orders = WorkOrders.objects.filter(
            work_order_id__in=assigned_work_order_ids
        )
    else:
        work_orders = WorkOrders.objects.all()

    # Κριτήρια αναζήτησης
    order_id = request.GET.get("work_order_id", "").strip()
    registration_no = request.GET.get("registration_no", "").strip()
    vin = request.GET.get("vin", "").strip()
    make = request.GET.get("make", "").strip()
    model = request.GET.get("model", "").strip()
    customer_name = request.GET.get("customer_name", "").strip()
    tax_number = request.GET.get("tax_number", "").strip()
    task_description = request.GET.get("task_description", "").strip()
    part = request.GET.get("part", "").strip()
    mechanic = request.GET.get("mechanic", "").strip()
    status = request.GET.get("status", "").strip()

    entry_from = request.GET.get("entry_from", "").strip()
    entry_to = request.GET.get("entry_to", "").strip()
    exit_from = request.GET.get("exit_from", "").strip()
    exit_to = request.GET.get("exit_to", "").strip()

    # Αριθμός δελτίου
    if order_id:
        if order_id.isdigit():
            work_orders = work_orders.filter(
                work_order_id=int(order_id)
            )
        else:
            work_orders = work_orders.none()

    # Πινακίδα - υποστήριξη ελληνικών και λατινικών
    if registration_no:
        greek_to_latin = str.maketrans({
            "Α": "A", "Β": "B", "Ε": "E",
            "Ζ": "Z", "Η": "H", "Ι": "I",
            "Κ": "K", "Μ": "M", "Ν": "N",
            "Ο": "O", "Ρ": "P", "Τ": "T",
            "Υ": "Y", "Χ": "X",
            "α": "a", "β": "b", "ε": "e",
            "ζ": "z", "η": "h", "ι": "i",
            "κ": "k", "μ": "m", "ν": "n",
            "ο": "o", "ρ": "p", "τ": "t",
            "υ": "y", "χ": "x",
        })

        latin_to_greek = str.maketrans(
            "ABEZHIKMNOPTYXabez hikmnoptyx".replace(" ", ""),
            "ΑΒΕΖΗΙΚΜΝΟΡΤΥΧαβεζηικμνορτυχ"
        )

        latin_version = registration_no.translate(greek_to_latin)
        greek_version = registration_no.translate(latin_to_greek)

        work_orders = (
            work_orders.filter(
                vehicle__registration_no__icontains=registration_no
            )
            | work_orders.filter(
                vehicle__registration_no__icontains=latin_version
            )
            | work_orders.filter(
                vehicle__registration_no__icontains=greek_version
            )
        ).distinct()

    # VIN
    if vin:
        work_orders = work_orders.filter(
            vehicle__vin__icontains=vin
        )

    # Μάρκα και μοντέλο
    if make:
        work_orders = work_orders.filter(
            vehicle__make__icontains=make
        )

    if model:
        work_orders = work_orders.filter(
            vehicle__model__icontains=model
        )

    # Στοιχεία πελάτη
    if customer_name:
        work_orders = work_orders.filter(
            vehicle__customer__full_name__icontains=customer_name
        )

    if tax_number:
        work_orders = work_orders.filter(
            vehicle__customer__tax_number__icontains=tax_number
        )

    # Περιγραφή εργασίας
    if task_description:
        work_orders = work_orders.filter(
            workordertasks__task_description__icontains=task_description
        )

    # Ανταλλακτικό: περιγραφή ή κωδικός
    if part:
        work_orders = work_orders.filter(
            workorderparts__part__description__icontains=part
        ) | work_orders.filter(
            workorderparts__part__part_code__icontains=part
        )

    # Μηχανικός: ονοματεπώνυμο ή username
    if mechanic:
        work_orders = work_orders.filter(
            workordertasks__mechanic__full_name__icontains=mechanic
        ) | work_orders.filter(
            workordertasks__mechanic__username__icontains=mechanic
        ) | work_orders.filter(
            workordertasks__mechanic_name_snapshot__icontains=mechanic
        )

    # Κατάσταση
    if status in ["PENDING", "COMPLETED", "CANCELLED"]:
        work_orders = work_orders.filter(
            status=status
        )

    # Ημερομηνίες εισόδου
    if entry_from:
        work_orders = work_orders.filter(
            entry_date__date__gte=entry_from
        )

    if entry_to:
        work_orders = work_orders.filter(
            entry_date__date__lte=entry_to
        )

    # Ημερομηνίες εξόδου
    if exit_from:
        work_orders = work_orders.filter(
            exit_date__date__gte=exit_from
        )

    if exit_to:
        work_orders = work_orders.filter(
            exit_date__date__lte=exit_to
        )

    work_orders = work_orders.select_related(
        "vehicle",
        "vehicle__customer"
    ).distinct().order_by("-work_order_id")

    return render(
        request,
        "garage/work_order_list.html",
        {
            "work_orders": work_orders,
            "filters": {
                "work_order_id": order_id,
                "registration_no": registration_no,
                "vin": vin,
                "make": make,
                "model": model,
                "customer_name": customer_name,
                "tax_number": tax_number,
                "task_description": task_description,
                "part": part,
                "mechanic": mechanic,
                "status": status,
                "entry_from": entry_from,
                "entry_to": entry_to,
                "exit_from": exit_from,
                "exit_to": exit_to,
            },
        },
    )




def add_work_order_part(request, work_order_id):
    if not request.user.is_authenticated:
        return redirect("user_login")

    if request.user.role not in ["OWNER", "RECEPTIONIST", "MECHANIC"]:
        return HttpResponseForbidden(
            "Δεν έχεις δικαίωμα προσθήκης ανταλλακτικών."
        )

    work_order = get_object_or_404(
        WorkOrders,
        work_order_id=work_order_id
    )

    if work_order.status != "PENDING":
        return redirect("work_order_list")

    is_mechanic = request.user.role == "MECHANIC"

    if is_mechanic:
        has_assignment = WorkOrderTasks.objects.filter(
            work_order=work_order,
            mechanic=request.user
        ).exists()

        if not has_assignment:
            return HttpResponseForbidden(
                "Δεν έχεις πρόσβαση σε αυτό το δελτίο."
            )

    if request.method == "POST":
        form = WorkOrderPartForm(
            request.POST,
            work_order=work_order,
            user=request.user
        )

        if form.is_valid():
            work_order_part = form.save(commit=False)

            work_order_part.work_order = work_order

            existing_part = WorkOrderParts.objects.filter(
                work_order=work_order,
                part=work_order_part.part,
                work_order_task=work_order_part.work_order_task
            ).first()

            if existing_part:
                # Αν υπάρχει ήδη, αυξάνουμε την ποσότητα.
                # Διατηρούμε την αρχική αποθηκευμένη τιμή.
                existing_part.quantity += work_order_part.quantity

                existing_part.save(
                    update_fields=["quantity"]
                )

            else:
                # Αν είναι νέο ανταλλακτικό, αποθηκεύουμε
                # την τρέχουσα τιμή του ως snapshot.
                work_order_part.unit_price_snapshot = (
                    work_order_part.part.unit_price
                )

                work_order_part.save()

            return redirect(
                "add_work_order_part",
                work_order_id=work_order_id
            )

    else:
        form = WorkOrderPartForm(
            work_order=work_order,
            user=request.user
        )

    parts = WorkOrderParts.objects.filter(
        work_order=work_order
    ).select_related(
        "part",
        "work_order_task"
    )

    return render(
        request,
        "garage/work_order_part_form.html",
        {
            "form": form,
            "work_order": work_order,
            "parts": parts,
            "is_mechanic": is_mechanic,
        }
    )

def generate_document_number(document_kind, document_year):
    prefixes = {
        "RECEIPT": "ΑΠΥ",
        "INVOICE": "ΤΠΥ",
        "CREDIT_NOTE": "ΠΤ",
        "OTHER": "ΑΛΛΟ",
    }

    prefix = prefixes.get(document_kind)

    if not prefix:
        raise ValueError("Μη έγκυρος τύπος παραστατικού.")

    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO document_sequences
                    (document_kind, document_year, last_number)
                VALUES (%s, %s, 1)
                ON CONFLICT (document_kind, document_year)
                DO UPDATE SET
                    last_number = document_sequences.last_number + 1
                RETURNING last_number
                """,
                [document_kind, document_year],
            )

            next_number = cursor.fetchone()[0]

    return f"{prefix}-{document_year}-{next_number:04d}"

def generate_document_number(document_kind, document_year):
    prefixes = {
        "RECEIPT": "ΑΠΥ",
        "INVOICE": "ΤΠΥ",
        "CREDIT_NOTE": "ΠΤ",
        "OTHER": "ΑΛΛΟ",
    }

    prefix = prefixes.get(document_kind)

    if not prefix:
        raise ValueError("Μη έγκυρος τύπος παραστατικού.")

    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO document_sequences
                    (document_kind, document_year, last_number)
                VALUES (%s, %s, 1)
                ON CONFLICT (document_kind, document_year)
                DO UPDATE SET
                    last_number = document_sequences.last_number + 1
                RETURNING last_number
                """,
                [document_kind, document_year],
            )

            next_number = cursor.fetchone()[0]

    return f"{prefix}-{document_year}-{next_number:04d}"

def complete_work_order(request, work_order_id):
    if (
        not request.user.is_authenticated
        or request.user.role not in ["OWNER", "RECEPTIONIST"]
    ):
        return HttpResponseForbidden(
            "Δεν έχεις δικαίωμα ολοκλήρωσης δελτίων εργασίας."
        )

    work_order = get_object_or_404(
        WorkOrders,
        work_order_id=work_order_id
    )

    if work_order.status != "PENDING":
        return redirect("work_order_list")

    pending_tasks = WorkOrderTasks.objects.filter(
        work_order=work_order,
        status="PENDING"
    )

    if pending_tasks.exists():
        messages.error(
            request,
            "Δεν μπορεί να ολοκληρωθεί το δελτίο. "
            "Υπάρχουν εργασίες που δεν έχουν ολοκληρωθεί."
        )

        return redirect(
            "view_work_order",
            work_order_id=work_order_id
        )

    if request.method == "POST":
        form = WorkOrderCompletionForm(
            request.POST,
            instance=work_order
        )

        if form.is_valid():
            exit_date = form.cleaned_data["exit_date"]
            document_kind = form.cleaned_data["document_kind"]
            document_year = timezone.localtime(exit_date).year

            with transaction.atomic():
                document_number = generate_document_number(
                    document_kind,
                    document_year
                )

                if not document_number:
                    raise ValueError(
                        "Δεν δημιουργήθηκε αριθμός παραστατικού."
                    )

                work_order = form.save(commit=False)

                work_order.exit_date = exit_date
                work_order.document_kind = document_kind
                work_order.document_number = document_number
                work_order.status = "COMPLETED"
                work_order.updated_at = timezone.now()

                print(
                    "GENERATED DOCUMENT NUMBER:",
                    work_order.document_number
                )

                work_order.save()

            return redirect("work_order_list")

    else:
        form = WorkOrderCompletionForm(
            instance=work_order,
            initial={
                "exit_date": timezone.localtime()
            }
        )

    return render(
        request,
        "garage/complete_work_order.html",
        {
            "form": form,
            "work_order": work_order,
        }
    )


def cancel_work_order(request, work_order_id):
    work_order = get_object_or_404(
        WorkOrders,
        work_order_id=work_order_id
    )

    # Μόνο ο ιδιοκτήτης επιτρέπεται να ακυρώνει δελτία.
    if not request.user.is_authenticated or request.user.role != "OWNER":
        print("AUTHENTICATED:", request.user.is_authenticated)
        print("USER:", request.user)
        print("USER ID:", request.user.pk)
        print("ROLE:", getattr(request.user, "role", None))
        return HttpResponseForbidden(
            "Δεν έχεις δικαίωμα ακύρωσης δελτίων εργασίας."
        )

    # Ακύρωση επιτρέπεται μόνο σε εκκρεμή δελτία.
    if work_order.status != "PENDING":
        return redirect("work_order_list")

    if request.method == "POST":
        form = WorkOrderCancellationForm(request.POST)

        if form.is_valid():
            work_order.cancellation_reason = (
                form.cleaned_data["cancellation_reason"]
            )
            work_order.cancelled_by = request.user
            work_order.status = "CANCELLED"
            work_order.updated_at = timezone.now()

            work_order.save()

            return redirect("work_order_list")

    else:
        form = WorkOrderCancellationForm()

    return render(
        request,
        "garage/cancel_work_order.html",
        {
            "work_order": work_order,
            "form": form,
        }
    )


def view_work_order(request, work_order_id):
    if not request.user.is_authenticated:
        return redirect("user_login")

    work_order = get_object_or_404(
        WorkOrders.objects.select_related(
            "vehicle",
            "vehicle__customer"
        ),
        work_order_id=work_order_id
    )

    is_mechanic = request.user.role == "MECHANIC"

    # Έλεγχος συμμετοχής μηχανικού
    is_participant = False

    if is_mechanic:
        is_participant = WorkOrderMechanics.objects.filter(
            work_order=work_order,
            mechanic=request.user
        ).exists()

    # Συμμετοχή μηχανικού στο δελτίο
    if (
        request.method == "POST"
        and request.POST.get("action") == "join_work_order"
    ):
        if not is_mechanic:
            return HttpResponseForbidden(
                "Μόνο οι μηχανικοί μπορούν να δηλώσουν συμμετοχή."
            )

        if work_order.status != "PENDING":
            return HttpResponseForbidden(
                "Δεν μπορείς να συμμετάσχεις σε μη εκκρεμές δελτίο."
            )

        WorkOrderMechanics.objects.get_or_create(
            work_order=work_order,
            mechanic=request.user
        )

        messages.success(
            request,
            "Η συμμετοχή σου στο δελτίο καταχωρίστηκε."
        )

        return redirect(
            "view_work_order",
            work_order_id=work_order_id
        )

    # Εφαρμογή προτύπου Service
    if (
        request.method == "POST"
        and request.POST.get("action") == "apply_template"
    ):
        if request.user.role not in [
            "OWNER", "RECEPTIONIST", "MECHANIC"
        ]:
            return HttpResponseForbidden(
                "Δεν έχεις δικαίωμα εφαρμογής προτύπων."
            )

        if work_order.status != "PENDING":
            return HttpResponseForbidden(
                "Το δελτίο εργασίας δεν είναι πλέον εκκρεμές."
            )

        if is_mechanic and not is_participant:
            return HttpResponseForbidden(
                "Πρέπει πρώτα να δηλώσεις συμμετοχή στο δελτίο."
            )

        template_id = request.POST.get(
            "template_id", ""
        ).strip()

        if not template_id.isdigit():
            messages.error(request, "Επίλεξε έγκυρο πρότυπο.")
            return redirect(
                "view_work_order",
                work_order_id=work_order_id
            )

        template = get_object_or_404(
            ServiceTemplates,
            template_id=int(template_id),
            is_active=True
        )

        template_tasks = ServiceTemplateTasks.objects.filter(
            template=template
        ).order_by("template_task_id")

        added_tasks = 0
        added_parts = 0

        for template_task in template_tasks:
            now = timezone.now()

            task = WorkOrderTasks.objects.create(
                work_order=work_order,
                task_description=template_task.task_description,
                status="PENDING",
                mechanic=request.user if is_mechanic else None,
                hours_worked=Decimal("0.00"),
                estimated_hours=template_task.default_hours,
                mechanic_name_snapshot=(
                    request.user.full_name if is_mechanic else None
                ),
                created_at=now,
                updated_at=now
            )

            added_tasks += 1

            template_parts = ServiceTemplateParts.objects.filter(
                template_task=template_task
            ).select_related("part")

            for template_part in template_parts:
                WorkOrderParts.objects.create(
                    work_order_task=task,
                    work_order=work_order,
                    part=template_part.part,
                    quantity=template_part.quantity,
                    unit_price_snapshot=template_part.part.unit_price
                )

                added_parts += 1

        messages.success(
            request,
            f"Το πρότυπο εφαρμόστηκε. "
            f"Προστέθηκαν {added_tasks} εργασίες "
            f"και {added_parts} ανταλλακτικά."
        )

        return redirect(
            "view_work_order",
            work_order_id=work_order_id
        )

    # Ολοκλήρωση μεμονωμένης εργασίας από μηχανικό
    if request.method == "POST":
        if not is_mechanic:
            return HttpResponseForbidden(
                "Δεν έχεις δικαίωμα ολοκλήρωσης εργασιών."
            )

        if not is_participant:
            return HttpResponseForbidden(
                "Δεν έχεις δηλώσει συμμετοχή στο δελτίο."
            )

        if work_order.status != "PENDING":
            return HttpResponseForbidden(
                "Το δελτίο εργασίας δεν είναι πλέον εκκρεμές."
            )

        task_id = request.POST.get("task_id")

        task = get_object_or_404(
            WorkOrderTasks,
            work_order_task_id=task_id,
            work_order=work_order,
            mechanic=request.user
        )

        if task.status != "PENDING":
            return HttpResponseForbidden(
                "Η εργασία δεν είναι πλέον εκκρεμής."
            )

        task.status = "COMPLETED"
        task.updated_at = timezone.now()
        task.save(update_fields=["status", "updated_at"])

        return redirect(
            "view_work_order",
            work_order_id=work_order_id
        )

    # Πρότυπα που μπορούν να εφαρμοστούν
    available_templates = ServiceTemplates.objects.filter(
        is_active=True
    ).order_by("name")

    # Φωτογραφίες δελτίου εργασίας
    work_order_photos = WorkOrderPhotos.objects.filter(
        work_order=work_order
    ).order_by("-uploaded_at")

    # Κοινά δεδομένα context
    common_context = {
        "work_order": work_order,
        "work_order_photos": work_order_photos,
        "MEDIA_URL": settings.MEDIA_URL,
        "is_mechanic": is_mechanic,
        "is_participant": is_participant,
        "can_join_work_order": (
            is_mechanic
            and not is_participant
            and work_order.status == "PENDING"
        ),
        "available_templates": available_templates,
    }

    # Προβολή από μηχανικό
    if is_mechanic:

        if not is_participant and work_order.status != "PENDING":
            return HttpResponseForbidden(
                "Δεν έχεις πρόσβαση σε αυτό το δελτίο εργασίας."
            )

        # Ο μηχανικός βλέπει όλες τις εργασίες ως ιστορικό.
        tasks = WorkOrderTasks.objects.filter(
            work_order=work_order
        ).select_related("mechanic")

        common_context.update({
            "tasks": tasks,
            "parts": [],
            "labor_entries": [],
        })

        return render(
            request,
            "garage/work_order_detail.html",
            common_context
        )

    # Προβολή από OWNER / RECEPTIONIST
    tasks = WorkOrderTasks.objects.filter(
        work_order=work_order
    ).select_related("mechanic")

    parts = WorkOrderParts.objects.filter(
        work_order=work_order
    ).select_related("part", "work_order_task")

    labor_entries = LaborEntries.objects.filter(
        work_order=work_order
    ).select_related("mechanic", "work_order_task")

    common_context.update({
        "tasks": tasks,
        "parts": parts,
        "labor_entries": labor_entries,
    })

    return render(
        request,
        "garage/work_order_detail.html",
        common_context
    )




def home(request):
    if not request.user.is_authenticated:
        return redirect("user_login")

    return render(request, "garage/home.html")

def user_login(request):
    if request.user.is_authenticated:
        return redirect("home")

    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")

        user = authenticate(
            request,
            username=username,
            password=password
        )

        if user is not None and user.is_active:
            login(request, user)
            return redirect("home")

        messages.error(request, "Λανθασμένο όνομα χρήστη ή κωδικός.")

    return render(request, "garage/login.html")


def user_logout(request):
    logout(request)
    return redirect("user_login")

def vehicle_history(request, vehicle_id):
    if not request.user.is_authenticated:
        return redirect("user_login")

    vehicle = get_object_or_404(
        Vehicles.objects.select_related("customer"),
        vehicle_id=vehicle_id
    )

    work_orders = (
        WorkOrders.objects
        .filter(vehicle_id=vehicle_id)
        .order_by("-entry_date")
        .prefetch_related(
            Prefetch(
                "workordertasks_set",
                queryset=WorkOrderTasks.objects.select_related("mechanic"),
                to_attr="history_tasks"
            ),
            Prefetch(
                "workorderparts_set",
                queryset=WorkOrderParts.objects.select_related("part"),
                to_attr="history_parts"
            ),
            Prefetch(
                "laborentries_set",
                queryset=LaborEntries.objects.select_related("mechanic"),
                to_attr="history_labor_entries"
            )
        )
    )

    return render(
        request,
        "garage/vehicle_history.html",
        {
            "vehicle": vehicle,
            "work_orders": work_orders
        }
    )

def service_template_list(request):
    if not request.user.is_authenticated:
        return redirect("user_login")

    if request.user.role not in ["OWNER", "RECEPTIONIST"]:
        return HttpResponseForbidden(
            "Δεν έχεις δικαίωμα προβολής προτύπων."
        )

    templates = ServiceTemplates.objects.all().order_by("name")

    return render(
        request,
        "garage/service_template_list.html",
        {"templates": templates}
    )

def create_service_template(request):
    if not request.user.is_authenticated:
        return redirect("user_login")

    if request.user.role != "OWNER":
        return HttpResponseForbidden(
            "Μόνο ο ιδιοκτήτης μπορεί να δημιουργήσει πρότυπα."
        )

    if request.method == "POST":
        form = ServiceTemplateForm(request.POST)

        if form.is_valid():
            template = form.save(commit=False)
            template.created_by = request.user
            template.created_at = timezone.now()
            template.save()

            messages.success(
                request,
                "Το πρότυπο δημιουργήθηκε επιτυχώς."
            )

            return redirect("service_template_list")
    else:
        form = ServiceTemplateForm(initial={"is_active": True})

    return render(
        request,
        "garage/service_template_form.html",
        {"form": form}
    )

def service_template_detail(request, template_id):
    if not request.user.is_authenticated:
        return redirect("user_login")

    if request.user.role != "OWNER":
        return HttpResponseForbidden(
            "Μόνο ο ιδιοκτήτης μπορεί να επεξεργάζεται πρότυπα."
        )

    template = get_object_or_404(
        ServiceTemplates,
        template_id=template_id
    )

    if request.method == "POST":
        form = ServiceTemplateTaskForm(request.POST)

        if form.is_valid():
            task = form.save(commit=False)
            task.template = template
            task.save()

            messages.success(
                request,
                "Η εργασία προστέθηκε στο πρότυπο."
            )

            return redirect(
                "service_template_detail",
                template_id=template_id
            )
    else:
        form = ServiceTemplateTaskForm()

    tasks = (
        ServiceTemplateTasks.objects
        .filter(template=template)
        .order_by("template_task_id")
        .prefetch_related("servicetemplateparts_set__part")
    )

    available_parts = Parts.objects.filter(
        is_active=True
    ).order_by("description")

    return render(
        request,
        "garage/service_template_detail.html",
        {
            "template": template,
            "tasks": tasks,
            "form": form,
            "available_parts": available_parts,
        }
    )

def add_service_template_part(request, template_task_id):
    if not request.user.is_authenticated:
        return redirect("user_login")

    if request.user.role != "OWNER":
        return HttpResponseForbidden(
            "Μόνο ο ιδιοκτήτης μπορεί να επεξεργάζεται πρότυπα."
        )

    template_task = get_object_or_404(
        ServiceTemplateTasks.objects.select_related("template"),
        template_task_id=template_task_id
    )

    if request.method == "POST":
        form = ServiceTemplatePartForm(request.POST)

        if form.is_valid():
            template_part = form.save(commit=False)
            template_part.template_task = template_task
            template_part.save()

            messages.success(
                request,
                "Το ανταλλακτικό προστέθηκε επιτυχώς."
            )

    return redirect(
        "service_template_detail",
        template_id=template_task.template.template_id
    )


@login_required
def user_list(request):
    if request.user.role != "OWNER":
        return HttpResponseForbidden(
            "Δεν έχεις δικαίωμα διαχείρισης χρηστών."
        )

    users = AppUsers.objects.all().order_by("role", "full_name")

    return render(
        request,
        "garage/user_list.html",
        {"users": users}
    )



@login_required
def edit_user(request, user_id):
    if request.user.role != "OWNER":
        return HttpResponseForbidden(
            "Δεν έχεις δικαίωμα διαχείρισης χρηστών."
        )

    user = get_object_or_404(AppUsers, user_id=user_id)

    if request.method == "POST":
        form = AppUserEditForm(request.POST, instance=user)

        if form.is_valid():
            new_role = form.cleaned_data["role"]
            new_is_active = form.cleaned_data["is_active"]

            # Προστασία του συνδεδεμένου OWNER
            if user.user_id == request.user.user_id:
                if new_role != "OWNER" or not new_is_active:
                    messages.error(
                        request,
                        "Δεν μπορείς να αλλάξεις τον ρόλο ή να "
                        "απενεργοποιήσεις τον δικό σου λογαριασμό."
                    )
                    return redirect("edit_user", user_id=user.user_id)

            # Προστασία του τελευταίου ενεργού OWNER
            if user.role == "OWNER" and user.is_active:
                will_remain_owner = (
                    new_role == "OWNER" and new_is_active
                )

                if not will_remain_owner:
                    other_active_owners = AppUsers.objects.filter(
                        role="OWNER",
                        is_active=True
                    ).exclude(user_id=user.user_id).count()

                    if other_active_owners == 0:
                        messages.error(
                            request,
                            "Πρέπει να υπάρχει τουλάχιστον ένας "
                            "ενεργός OWNER."
                        )
                        return redirect("edit_user", user_id=user.user_id)

            form.save()

            messages.success(
                request,
                "Ο χρήστης ενημερώθηκε επιτυχώς."
            )
            return redirect("user_list")

    else:
        form = AppUserEditForm(instance=user)

    return render(request, "garage/user_edit.html", {
        "form": form,
        "edited_user": user,
    })




@login_required
def delete_user(request, user_id):
    if request.user.role != "OWNER":
        return HttpResponseForbidden(
            "Δεν έχεις δικαίωμα διαχείρισης χρηστών."
        )

    if request.method != "POST":
        return HttpResponseForbidden(
            "Η διαγραφή επιτρέπεται μόνο με POST."
        )

    user = get_object_or_404(AppUsers, user_id=user_id)

    if user.user_id == request.user.user_id:
        messages.error(
            request,
            "Δεν μπορείς να διαγράψεις τον λογαριασμό σου."
        )
        return redirect("user_list")

    if user.role == "OWNER":
        messages.error(
            request,
            "Δεν επιτρέπεται η διαγραφή λογαριασμού OWNER."
        )
        return redirect("user_list")

    # Οι παλιές εργασίες και εργατοώρες διατηρούνται
    # μέσω των mechanic_name_snapshot.
    historical_relations = {
        "WorkOrderTasks",
        "LaborEntries",
    }

    for relation in AppUsers._meta.related_objects:
        related_model = relation.related_model

        if related_model.__name__ in historical_relations:
            continue

        field_name = relation.field.name

        if related_model._base_manager.filter(
            **{field_name: user}
        ).exists():
            messages.error(
                request,
                "Ο χρήστης έχει άλλες συνδεδεμένες εγγραφές. "
                "Δεν επιτρέπεται η διαγραφή του."
            )
            return redirect("user_list")

    username = user.username
    user.delete()

    messages.success(
        request,
        f"Ο χρήστης {username} διαγράφηκε επιτυχώς. "
        "Το ιστορικό εργασιών και εργατοωρών διατηρήθηκε."
    )

    return redirect("user_list")



def import_parts_csv(request):
    if not request.user.is_authenticated:
        return redirect("user_login")

    if request.user.role not in ["OWNER", "RECEPTIONIST"]:
        return HttpResponseForbidden(
            "Δεν έχεις δικαίωμα εισαγωγής ανταλλακτικών."
        )

    if request.method == "POST":
        form = PartsImportForm(request.POST, request.FILES)

        if form.is_valid():
            uploaded_file = form.cleaned_data["file"]

            try:
                content = uploaded_file.read().decode("utf-8-sig")
                reader = csv.DictReader(io.StringIO(content))

                required_columns = {
                    "part_code",
                    "description",
                    "manufacturer",
                    "unit_price",
                    "is_active",
                }

                if not reader.fieldnames or not required_columns.issubset(
                    set(reader.fieldnames)
                ):
                    form.add_error(
                        "file",
                        "Το CSV πρέπει να περιέχει τις στήλες: "
                        "part_code, description, manufacturer, "
                        "unit_price, is_active."
                    )
                else:
                    rows_read = 0
                    rows_inserted = 0
                    rows_updated = 0
                    rows_failed = 0
                    errors = []

                    for line_number, row in enumerate(reader, start=2):
                        if not any(
                            value and value.strip()
                            for value in row.values()
                            if isinstance(value, str)
                        ):
                            continue

                        rows_read += 1

                        try:
                            part_code = (row["part_code"] or "").strip()
                            description = (row["description"] or "").strip()
                            manufacturer = (
                                row["manufacturer"] or ""
                            ).strip()
                            price_text = (
                                row["unit_price"] or ""
                            ).strip()
                            active_text = (
                                row["is_active"] or ""
                            ).strip().lower()

                            if not part_code or len(part_code) > 30:
                                raise ValueError(
                                    "Μη έγκυρος κωδικός ανταλλακτικού."
                                )

                            if not description or len(description) > 100:
                                raise ValueError(
                                    "Μη έγκυρη περιγραφή."
                                )

                            if len(manufacturer) > 50:
                                raise ValueError(
                                    "Το όνομα κατασκευαστή είναι πολύ μεγάλο."
                                )

                            try:
                                price = Decimal(price_text)
                            except InvalidOperation:
                                raise ValueError(
                                    "Μη έγκυρη τιμή ανταλλακτικού."
                                )

                            if not price.is_finite() or price < 0:
                                raise ValueError(
                                    "Η τιμή πρέπει να είναι θετικός αριθμός ή μηδέν."
                                )

                            if active_text in ["true", "1", "yes"]:
                                is_active = True
                            elif active_text in ["false", "0", "no"]:
                                is_active = False
                            else:
                                raise ValueError(
                                    "Το is_active πρέπει να είναι "
                                    "true ή false."
                                )

                            part = Parts.objects.filter(
                                part_code=part_code
                            ).first()

                            if part:
                                part.description = description
                                part.manufacturer = manufacturer or None
                                part.unit_price = price
                                part.is_active = is_active
                                part.updated_at = timezone.now()
                                part.save()

                                rows_updated += 1
                            else:
                                Parts.objects.create(
                                    part_code=part_code,
                                    description=description,
                                    manufacturer=manufacturer or None,
                                    unit_price=price,
                                    is_active=is_active,
                                    updated_at=timezone.now(),
                                )

                                rows_inserted += 1

                        except (ValueError, InvalidOperation, TypeError) as error:
                            rows_failed += 1
                            errors.append(
                                f"Γραμμή {line_number}: {error}"
                            )

                    CsvImportBatches.objects.create(
                        imported_by=request.user,
                        source_filename=uploaded_file.name,
                        imported_at=timezone.now(),
                        rows_read=rows_read,
                        rows_inserted=rows_inserted,
                        rows_updated=rows_updated,
                        rows_failed=rows_failed,
                        error_report="\n".join(errors) if errors else None,
                    )

                    messages.success(
                        request,
                        f"Η εισαγωγή ολοκληρώθηκε. "
                        f"Νέα: {rows_inserted}, "
                        f"Ενημερωμένα: {rows_updated}, "
                        f"Αποτυχημένα: {rows_failed}."
                    )

                    return redirect("import_parts_csv")

            except UnicodeDecodeError:
                form.add_error(
                    "file",
                    "Το αρχείο πρέπει να έχει κωδικοποίηση UTF-8."
                )

    else:
        form = PartsImportForm()

    return render(
        request,
        "garage/parts_import.html",
        {"form": form},
    )

def upload_work_order_photo(request, work_order_id):
    if not request.user.is_authenticated:
        return redirect("user_login")

    if request.user.role not in ["OWNER", "RECEPTIONIST", "MECHANIC"]:
        return HttpResponseForbidden(
            "Δεν έχεις δικαίωμα μεταφόρτωσης φωτογραφιών."
        )

    work_order = get_object_or_404(
        WorkOrders,
        work_order_id=work_order_id
    )

    is_mechanic = request.user.role == "MECHANIC"

    if is_mechanic:
        has_assignment = WorkOrderTasks.objects.filter(
            work_order=work_order,
            mechanic=request.user
        ).exists()

        if not has_assignment:
            return HttpResponseForbidden(
                "Δεν έχεις πρόσβαση σε αυτό το δελτίο."
            )

    if work_order.status != "PENDING":
        return HttpResponseForbidden(
            "Δεν μπορείς να προσθέσεις φωτογραφίες σε ολοκληρωμένο δελτίο."
        )

    if request.method == "POST":
        form = WorkOrderPhotoForm(
            request.POST,
            request.FILES
        )

        if form.is_valid():
            photo = form.cleaned_data["photo"]
            photo_category = form.cleaned_data["photo_category"]
            caption = form.cleaned_data["caption"]

            extension = os.path.splitext(photo.name)[1].lower()

            filename = (
                f"work_orders/{work_order_id}/"
                f"{timezone.now().strftime('%Y%m%d%H%M%S%f')}"
                f"{extension}"
            )

            saved_path = default_storage.save(
                filename,
                ContentFile(photo.read())
            )

            WorkOrderPhotos.objects.create(
                work_order=work_order,
                uploaded_by=request.user,
                photo_url=saved_path,
                photo_category=photo_category,
                caption=caption or None,
                uploaded_at=timezone.now()
            )

            messages.success(
                request,
                "Η φωτογραφία αποθηκεύτηκε επιτυχώς."
            )

            return redirect(
                "view_work_order",
                work_order_id=work_order_id
            )

    else:
        form = WorkOrderPhotoForm()

    return render(
        request,
        "garage/work_order_photo_form.html",
        {
            "form": form,
            "work_order": work_order,
        }
    )

def appointment_list(request):
    if not request.user.is_authenticated:
        return redirect("user_login")

    if request.user.role not in ["OWNER", "RECEPTIONIST"]:
        return HttpResponseForbidden(
            "Δεν έχεις δικαίωμα πρόσβασης στα ραντεβού."
        )

    appointments = (
        Appointments.objects
        .select_related("vehicle", "created_by")
        .order_by("scheduled_at")
    )

    return render(
        request,
        "garage/appointment_list.html",
        {"appointments": appointments},
    )


def create_appointment(request):
    if (
        not request.user.is_authenticated
        or request.user.role not in ["OWNER", "RECEPTIONIST"]
    ):
        return HttpResponseForbidden(
            "Δεν έχεις δικαίωμα δημιουργίας ραντεβού."
        )

    if request.method == "POST":
        form = AppointmentForm(request.POST)

        if form.is_valid():
            appointment = form.save(commit=False)
            appointment.created_by = request.user
            appointment.status = "SCHEDULED"
            appointment.created_at = timezone.now()
            appointment.save()

            return redirect("appointment_list")

    else:
        form = AppointmentForm()

    return render(
        request,
        "garage/appointment_form.html",
        {"form": form},
    )


def _send_email_notification(notification):
    try:
        result = send_mail(
            subject=notification.subject,
            message=notification.body,
            from_email=None,
            recipient_list=[notification.recipient_email],
            fail_silently=False,
        )

        if result == 0:
            raise Exception("Το Django δεν επιβεβαίωσε την αποστολή.")

        notification.status = "SENT"
        notification.sent_at = timezone.now()
        notification.error_message = None

    except Exception as error:
        notification.status = "FAILED"
        notification.sent_at = None
        notification.error_message = str(error)

    notification.save()


def email_notification_list(request):
    if not request.user.is_authenticated:
        return redirect("user_login")

    if request.user.role not in ["OWNER", "RECEPTIONIST"]:
        return HttpResponseForbidden(
            "Δεν έχεις δικαίωμα πρόσβασης στο ιστορικό email."
        )

    notifications = (
        EmailNotifications.objects
        .select_related("customer", "work_order", "appointment")
        .order_by("-created_at")
    )

    return render(
        request,
        "garage/email_notification_list.html",
        {"notifications": notifications},
    )


def create_email_notification(request):
    if not request.user.is_authenticated:
        return redirect("user_login")

    if request.user.role not in ["OWNER", "RECEPTIONIST"]:
        return HttpResponseForbidden(
            "Δεν έχεις δικαίωμα αποστολής email."
        )

    if request.method == "POST":
        form = EmailNotificationForm(request.POST)

        if form.is_valid():
            notification = form.save(commit=False)
            notification.status = "PENDING"
            notification.scheduled_at = timezone.now()
            notification.created_at = timezone.now()
            notification.save()

            _send_email_notification(notification)

            return redirect("email_notification_list")

    else:
        form = EmailNotificationForm()

    return render(
        request,
        "garage/email_notification_form.html",
        {"form": form},
    )


def resend_email_notification(request, notification_id):
    if not request.user.is_authenticated:
        return redirect("user_login")

    if request.user.role not in ["OWNER", "RECEPTIONIST"]:
        return HttpResponseForbidden(
            "Δεν έχεις δικαίωμα επαναποστολής email."
        )

    if request.method != "POST":
        return HttpResponseForbidden("Μη επιτρεπτή μέθοδος.")

    original = get_object_or_404(
        EmailNotifications,
        notification_id=notification_id,
    )

    notification = EmailNotifications.objects.create(
        customer=original.customer,
        work_order=original.work_order,
        appointment=original.appointment,
        recipient_email=original.recipient_email,
        subject=original.subject,
        body=original.body,
        status="PENDING",
        scheduled_at=timezone.now(),
        created_at=timezone.now(),
    )

    _send_email_notification(notification)

    return redirect("email_notification_list")


def part_compatibility_list(request):
    if not request.user.is_authenticated:
        return redirect("user_login")

    if request.user.role not in ["OWNER", "RECEPTIONIST"]:
        return HttpResponseForbidden(
            "Δεν έχεις δικαίωμα διαχείρισης συμβατότητας ανταλλακτικών."
        )

    compatibilities = (
        PartCompatibility.objects
        .select_related("part")
        .order_by("make", "model", "part__description")
    )

    return render(
        request,
        "garage/part_compatibility_list.html",
        {"compatibilities": compatibilities},
    )


def create_part_compatibility(request):
    if not request.user.is_authenticated:
        return redirect("user_login")

    if request.user.role not in ["OWNER", "RECEPTIONIST"]:
        return HttpResponseForbidden(
            "Δεν έχεις δικαίωμα προσθήκης συμβατότητας."
        )

    if request.method == "POST":
        form = PartCompatibilityForm(request.POST)

        if form.is_valid():
            form.save()
            return redirect("part_compatibility_list")
    else:
        form = PartCompatibilityForm()

    return render(
        request,
        "garage/part_compatibility_form.html",
        {"form": form},
    )

def import_part_compatibilities_csv(request):
    if not request.user.is_authenticated:
        return redirect("user_login")

    if request.user.role not in ["OWNER", "RECEPTIONIST"]:
        return HttpResponseForbidden(
            "Δεν έχεις δικαίωμα εισαγωγής συμβατοτήτων."
        )

    if request.method == "POST":
        form = PartsImportForm(request.POST, request.FILES)

        if form.is_valid():
            uploaded_file = form.cleaned_data["file"]

            try:
                content = uploaded_file.read().decode("utf-8-sig")
                reader = csv.DictReader(io.StringIO(content))

                required_columns = {
                    "part_code",
                    "make",
                    "model",
                }

                if not reader.fieldnames or not required_columns.issubset(
                    set(reader.fieldnames)
                ):
                    form.add_error(
                        "file",
                        "Το CSV πρέπει να περιέχει τις στήλες: "
                        "part_code, make, model."
                    )

                else:
                    rows_read = 0
                    rows_inserted = 0
                    rows_skipped = 0
                    rows_failed = 0
                    errors = []

                    for line_number, row in enumerate(reader, start=2):
                        if not any(
                            value and value.strip()
                            for value in row.values()
                            if isinstance(value, str)
                        ):
                            continue

                        rows_read += 1

                        try:
                            part_code = (
                                row["part_code"] or ""
                            ).strip()

                            make = (
                                row["make"] or ""
                            ).strip()

                            model = (
                                row["model"] or ""
                            ).strip()

                            if not part_code:
                                raise ValueError(
                                    "Λείπει ο κωδικός ανταλλακτικού."
                                )

                            if not make or len(make) > 40:
                                raise ValueError(
                                    "Μη έγκυρη μάρκα οχήματος."
                                )

                            if not model or len(model) > 50:
                                raise ValueError(
                                    "Μη έγκυρο μοντέλο οχήματος."
                                )

                            part = Parts.objects.filter(
                                part_code=part_code
                            ).first()

                            if not part:
                                raise ValueError(
                                    f"Δεν βρέθηκε ανταλλακτικό "
                                    f"με κωδικό {part_code}."
                                )

                            existing = PartCompatibility.objects.filter(
                                part=part,
                                make__iexact=make,
                                model__iexact=model,
                            ).exists()

                            if existing:
                                rows_skipped += 1
                                continue

                            PartCompatibility.objects.create(
                                part=part,
                                make=make,
                                model=model,
                            )

                            rows_inserted += 1

                        except (ValueError, TypeError) as error:
                            rows_failed += 1
                            errors.append(
                                f"Γραμμή {line_number}: {error}"
                            )

                    messages.success(
                        request,
                        f"Η εισαγωγή συμβατοτήτων ολοκληρώθηκε. "
                        f"Νέες: {rows_inserted}, "
                        f"Διπλότυπα: {rows_skipped}, "
                        f"Αποτυχημένες: {rows_failed}."
                    )

                    if errors:
                        messages.error(
                            request,
                            "\n".join(errors)
                        )

                    return redirect(
                        "import_part_compatibilities_csv"
                    )

            except UnicodeDecodeError:
                form.add_error(
                    "file",
                    "Το αρχείο πρέπει να έχει κωδικοποίηση UTF-8."
                )

    else:
        form = PartsImportForm()

    return render(
        request,
        "garage/part_compatibility_import.html",
        {"form": form},
    )


def customer_list(request):
    if not request.user.is_authenticated:
        return redirect("user_login")

    if request.user.role not in ["OWNER", "RECEPTIONIST"]:
        return HttpResponseForbidden(
            "Δεν έχεις δικαίωμα προβολής πελατών."
        )

    search = request.GET.get("search", "").strip()

    customers = Customers.objects.all()

    if search:
        customers = customers.filter(
            Q(full_name__icontains=search)
            | Q(tax_number__icontains=search)
            | Q(phone__icontains=search)
            | Q(email__icontains=search)
        )

    customers = customers.order_by("full_name")

    return render(
        request,
        "garage/customer_list.html",
        {
            "customers": customers,
            "search": search,
        }
    )


def vehicle_list(request):
    if not request.user.is_authenticated:
        return redirect("user_login")

    if request.user.role not in ["OWNER", "RECEPTIONIST"]:
        return HttpResponseForbidden(
            "Δεν έχεις δικαίωμα προβολής οχημάτων."
        )

    search = request.GET.get("search", "").strip()
    customer_id = request.GET.get("customer_id", "").strip()

    vehicles = Vehicles.objects.select_related("customer")

    if customer_id.isdigit():
        vehicles = vehicles.filter(customer_id=int(customer_id))
    else:
        customer_id = ""

    if search:
        vehicles = vehicles.filter(
            Q(registration_no__icontains=search)
            | Q(vin__icontains=search)
            | Q(make__icontains=search)
            | Q(model__icontains=search)
            | Q(customer__full_name__icontains=search)
            | Q(customer__tax_number__icontains=search)
        )

    vehicles = vehicles.order_by("registration_no")

    return render(
        request,
        "garage/vehicle_list.html",
        {
            "vehicles": vehicles,
            "search": search,
            "customer_id": customer_id,
        }
    )

def generate_document_number(document_kind, document_year):
    prefixes = {
        "RECEIPT": "ΑΠΥ",
        "INVOICE": "ΤΠΥ",
        "CREDIT_NOTE": "ΠΤ",
        "OTHER": "ΑΛΛΟ",
    }

    prefix = prefixes.get(document_kind)

    if not prefix:
        raise ValueError("Μη έγκυρος τύπος παραστατικού.")

    with transaction.atomic():
        sequence, created = DocumentSequences.objects.get_or_create(
            document_kind=document_kind,
            document_year=document_year,
            defaults={"last_number": 0},
        )

        sequence = DocumentSequences.objects.select_for_update().get(
            pk=sequence.pk
        )

        sequence.last_number += 1
        sequence.save(update_fields=["last_number"])

        return (
            f"{prefix}-{document_year}-"
            f"{sequence.last_number:04d}"
        )