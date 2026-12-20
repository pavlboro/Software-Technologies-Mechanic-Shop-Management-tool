
from django import forms
from .models import (WorkOrders,Customers,Vehicles,WorkOrderTasks,Parts,WorkOrderParts,AppUsers,
    LaborEntries,ServiceTemplates,ServiceTemplateTasks,ServiceTemplateParts,WorkshopSettings,Appointments,
    EmailNotifications,PartCompatibility)
from django.utils import timezone


ODOMETER_REASON_CHOICES = [
    ("", "— Επίλεξε αιτιολογία —"),
    ("Λανθασμένη προηγούμενη καταχώριση", "Λανθασμένη προηγούμενη καταχώριση"),
    (
        "Αντικατάσταση ή επισκευή πίνακα οργάνων",
        "Αντικατάσταση ή επισκευή πίνακα οργάνων",
    ),
    ("Αλλαγή ή επισκευή κοντέρ", "Αλλαγή ή επισκευή κοντέρ"),
    ("Αλλαγή μονάδας μέτρησης", "Αλλαγή μονάδας μέτρησης"),
    ("OTHER", "Άλλο"),
]


class WorkOrderPhotoForm(forms.Form):
    photo = forms.ImageField(
        label="Φωτογραφία",
        required=True
    )

    photo_category = forms.ChoiceField(
        label="Κατηγορία φωτογραφίας",
        choices=[
            ("INTAKE", "Παραλαβή"),
            ("DAMAGE", "Βλάβη"),
            ("REPAIR", "Επισκευή"),
            ("OTHER", "Άλλο"),
        ]
    )

    caption = forms.CharField(
        label="Περιγραφή",
        max_length=250,
        required=False
    )

    def clean_photo(self):
        photo = self.cleaned_data["photo"]

        if photo.size > 10 * 1024 * 1024:
            raise forms.ValidationError(
                "Η φωτογραφία δεν μπορεί να ξεπερνά τα 10 MB."
            )

        if photo.content_type not in [
            "image/jpeg",
            "image/png",
        ]:
            raise forms.ValidationError(
                "Επιτρέπονται μόνο αρχεία JPG και PNG."
            )

        return photo


class MechanicForm(forms.ModelForm):
    password = forms.CharField(
        label="Κωδικός",
        widget=forms.PasswordInput
    )

    class Meta:
        model = AppUsers
        fields = ["username", "full_name", "email", "password"]
        labels = {
            "username": "Όνομα χρήστη",
            "full_name": "Ονοματεπώνυμο",
            "email": "Email",
        }

    def save(self, commit=True):
        mechanic = super().save(commit=False)
        mechanic.role = "MECHANIC"
        mechanic.is_active = True
        mechanic.set_password(self.cleaned_data["password"])

        if commit:
            from django.utils import timezone
            now = timezone.now()
            mechanic.created_at = now
            mechanic.updated_at = now
            mechanic.save()

        return mechanic


class ReceptionistForm(forms.ModelForm):
    password = forms.CharField(
        label="Κωδικός",
        widget=forms.PasswordInput
    )

    class Meta:
        model = AppUsers
        fields = ["username", "full_name", "email", "password"]
        labels = {
            "username": "Όνομα χρήστη",
            "full_name": "Ονοματεπώνυμο",
            "email": "Email",
        }

    def save(self, commit=True):
        receptionist = super().save(commit=False)
        receptionist.role = "RECEPTIONIST"
        receptionist.is_active = True
        receptionist.set_password(self.cleaned_data["password"])

        if commit:
            from django.utils import timezone
            now = timezone.now()
            receptionist.created_at = now
            receptionist.updated_at = now
            receptionist.save()

        return receptionist


class WorkOrderForm(forms.ModelForm):
    odometer_km = forms.IntegerField(
        label="Χιλιόμετρα",
        min_value=0,
        error_messages={
            "required": "Συμπλήρωσε τα χιλιόμετρα.",
            "invalid": "Τα χιλιόμετρα πρέπει να είναι ακέραιος αριθμός.",
            "min_value": "Τα χιλιόμετρα δεν μπορεί να είναι αρνητικά.",
        },
    )

    odometer_reason = forms.ChoiceField(
        label="Αιτιολογία χιλιομέτρων",
        choices=ODOMETER_REASON_CHOICES,
        required=False,
    )

    odometer_reason_other = forms.CharField(
        label="Περιγραφή άλλης αιτιολογίας",
        required=False,
        max_length=250,
    )

    class Meta:
        model = WorkOrders
        fields = [
            "vehicle",
            "odometer_km",
            "odometer_reason",
            "odometer_reason_other",
            "customer_complaint",
            "diagnosis",
        ]

        labels = {
            "vehicle": "Όχημα",
            "odometer_km": "Χιλιόμετρα",
            "customer_complaint": "Παράπονο πελάτη",
            "diagnosis": "Διάγνωση",
        }

        widgets = {
            "odometer_reason_other": forms.TextInput(
                attrs={"placeholder": "Περιέγραψε την αιτιολογία"}
            ),
            "customer_complaint": forms.Textarea(attrs={"rows": 3}),
            "diagnosis": forms.Textarea(attrs={"rows": 3}),
        }

    def clean_vehicle(self):
        vehicle = self.cleaned_data.get("vehicle")

        if vehicle is None:
            raise forms.ValidationError("Επίλεξε όχημα.")

        return vehicle

    def clean_customer_complaint(self):
        complaint = self.cleaned_data.get("customer_complaint")

        if not complaint or not complaint.strip():
            raise forms.ValidationError(
                "Συμπλήρωσε το παράπονο του πελάτη."
            )

        return complaint.strip()

    def clean(self):
        cleaned_data = super().clean()

        vehicle = cleaned_data.get("vehicle")
        odometer_km = cleaned_data.get("odometer_km")
        odometer_reason = cleaned_data.get("odometer_reason")
        other_reason = (
            cleaned_data.get("odometer_reason_other") or ""
        ).strip()

        if odometer_reason == "OTHER":
            if not other_reason:
                self.add_error(
                    "odometer_reason_other",
                    "Περιέγραψε την αιτιολογία.",
                )
            else:
                odometer_reason = f"Άλλο: {other_reason}"
                cleaned_data["odometer_reason"] = odometer_reason

        if vehicle and odometer_km is not None:
            previous_order = (
                WorkOrders.objects
                .filter(vehicle=vehicle)
                .order_by(
                    "-odometer_km",
                    "-entry_date",
                    "-work_order_id"
                )
                .first()
            )

            if (
                previous_order
                and odometer_km < previous_order.odometer_km
            ):
                if not (odometer_reason or "").strip():
                    self.add_error(
                        "odometer_reason",
                        f"Τα χιλιόμετρα είναι λιγότερα από την προηγούμενη "
                        f"ένδειξη ({previous_order.odometer_km}). "
                        f"Επίλεξε αιτιολογία.",
                    )

        if not (cleaned_data.get("odometer_reason") or "").strip():
            cleaned_data["odometer_reason"] = None

        return cleaned_data


class CustomerForm(forms.ModelForm):
    tax_number = forms.CharField(
        label="ΑΦΜ",
        required=True,
        max_length=9,
        min_length=9,
    )

    email = forms.EmailField(
        label="Email",
        required=True,
    )

    class Meta:
        model = Customers
        fields = [
            "full_name",
            "tax_number",
            "phone",
            "email",
            "address",
        ]

        labels = {
            "full_name": "Ονοματεπώνυμο",
            "phone": "Τηλέφωνο",
            "address": "Διεύθυνση",
        }

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()

        query = Customers.objects.filter(
            email__iexact=email
        )

        if self.instance.pk:
            query = query.exclude(pk=self.instance.pk)

        if query.exists():
            raise forms.ValidationError(
                "Υπάρχει ήδη πελάτης με αυτό το email."
            )

        return email

    def clean_tax_number(self):
        tax_number = self.cleaned_data["tax_number"].strip()

        if not tax_number.isdigit():
            raise forms.ValidationError(
                "Το ΑΦΜ πρέπει να περιέχει μόνο αριθμούς."
            )

        if len(tax_number) != 9:
            raise forms.ValidationError(
                "Το ΑΦΜ πρέπει να αποτελείται από 9 ψηφία."
            )

        query = Customers.objects.filter(
            tax_number=tax_number
        )

        if self.instance.pk:
            query = query.exclude(pk=self.instance.pk)

        if query.exists():
            raise forms.ValidationError(
                "Υπάρχει ήδη πελάτης με αυτό το ΑΦΜ."
            )

        return tax_number

    def clean_phone(self):
        phone = self.cleaned_data["phone"].strip()

        digits = "".join(
            char for char in phone if char.isdigit()
        )

        if len(digits) < 10:
            raise forms.ValidationError(
                "Το κινητό πρέπει να έχει τουλάχιστον 10 ψηφία."
            )

        return phone


class VehicleForm(forms.ModelForm):
    customer = forms.ModelChoiceField(
        queryset=Customers.objects.all(),
        label="Πελάτης",
        empty_label="Επιλέξτε πελάτη",
    )

    fuel = forms.ChoiceField(
        label="Καύσιμο",
        choices=[
            ("", "Επιλέξτε καύσιμο"),
            ("PETROL", "Βενζίνη"),
            ("DIESEL", "Πετρέλαιο (Diesel)"),
            ("LPG", "Υγραέριο (LPG)"),
            ("CNG", "Φυσικό αέριο (CNG)"),
            ("HYBRID", "Υβριδικό"),
            ("ELECTRIC", "Ηλεκτρικό"),
            ("OTHER", "Άλλο"),
        ],
    )

    class Meta:
        model = Vehicles
        fields = [
            "customer",
            "registration_no",
            "vin",
            "make",
            "model",
            "first_registration_date",
            "fuel",
            "engine_cc",
            "engine_number",
        ]

        labels = {
            "customer": "Πελάτης",
            "registration_no": "Αριθμός κυκλοφορίας",
            "vin": "Αριθμός πλαισίου (VIN)",
            "make": "Κατασκευαστής",
            "model": "Μοντέλο",
            "first_registration_date": "Ημερομηνία πρώτης κυκλοφορίας",
            "fuel": "Καύσιμο",
            "engine_cc": "Κυβισμός (κ.εκ.)",
            "engine_number": "Αριθμός κινητήρα",
        }

        widgets = {
            "first_registration_date": forms.DateInput(
                attrs={"type": "date"}
            ),
        }

    def clean_registration_no(self):
        registration_no = self.cleaned_data["registration_no"].strip().upper()

        query = Vehicles.objects.filter(
            registration_no__iexact=registration_no
        )

        if self.instance.pk:
            query = query.exclude(pk=self.instance.pk)

        if query.exists():
            raise forms.ValidationError(
                "Αυτός ο αριθμός κυκλοφορίας έχει ήδη καταχωριστεί."
            )

        return registration_no

    def clean_vin(self):
        vin = self.cleaned_data["vin"].strip().upper()

        if len(vin) != 17:
            raise forms.ValidationError(
                "Το VIN πρέπει να αποτελείται από 17 χαρακτήρες."
            )

        query = Vehicles.objects.filter(vin__iexact=vin)

        if self.instance.pk:
            query = query.exclude(pk=self.instance.pk)

        if query.exists():
            raise forms.ValidationError(
                "Αυτός ο αριθμός πλαισίου έχει ήδη καταχωριστεί."
            )

        return vin

    def clean_first_registration_date(self):
        registration_date = self.cleaned_data["first_registration_date"]

        if registration_date and registration_date > timezone.localdate():
            raise forms.ValidationError(
                "Η ημερομηνία πρώτης κυκλοφορίας δεν μπορεί να είναι μελλοντική."
            )

        return registration_date

    def clean_engine_cc(self):
        engine_cc = self.cleaned_data["engine_cc"]

        if engine_cc is not None and engine_cc < 0:
            raise forms.ValidationError(
                "Ο κυβισμός δεν μπορεί να είναι αρνητικός."
            )

        return engine_cc


class WorkOrderDiagnosisForm(forms.ModelForm):
    class Meta:
        model = WorkOrders
        fields = ["diagnosis"]
        labels = {
            "diagnosis": "Διάγνωση μηχανικού",
        }
        widgets = {
            "diagnosis": forms.Textarea(attrs={"rows": 4}),
        }


class WorkOrderTaskForm(forms.ModelForm):
    mechanic = forms.ModelChoiceField(
        queryset=AppUsers.objects.filter(role="MECHANIC", is_active=True).order_by("full_name"),
        label="Τεχνικός",
        required=False,
        empty_label="Επίλεξε τεχνικό",
    )

    hours_worked = forms.DecimalField(
        label="Ώρες εργασίας",
        min_value=0,
        max_digits=6,
        decimal_places=2,
        required=True,
    )

    class Meta:
        model = WorkOrderTasks
        fields = ["task_description", "mechanic", "hours_worked"]
        labels = {
            "task_description": "Περιγραφή εργασίας",
        }
        widgets = {
            "task_description": forms.Textarea(attrs={"rows": 3}),
        }

    def clean_task_description(self):
        description = self.cleaned_data.get("task_description", "").strip()

        if not description:
            raise forms.ValidationError("Συμπλήρωσε την περιγραφή της εργασίας.")

        return description


class WorkOrderPartForm(forms.ModelForm):
    part = forms.ModelChoiceField(
        queryset=Parts.objects.none(),
        label="Ανταλλακτικό",
        empty_label="Επίλεξε ανταλλακτικό",
    )

    quantity = forms.DecimalField(
        label="Ποσότητα",
        min_value=1,
        max_digits=10,
        decimal_places=2,
    )

    class Meta:
        model = WorkOrderParts
        fields = ["part", "quantity", "work_order_task"]
        labels = {
            "work_order_task": "Εργασία (προαιρετικά)",
        }

    def __init__(self, *args, work_order=None, user=None, **kwargs):
        super().__init__(*args, **kwargs)

        self.work_order = work_order
        self.user = user

        self.fields["work_order_task"].required = False
        self.fields["work_order_task"].empty_label = "Επίλεξε εργασία"

        if work_order is not None:
            # Εμφάνιση μόνο ενεργών ανταλλακτικών
            # που είναι συμβατά με το συγκεκριμένο όχημα.
            compatible_part_ids = PartCompatibility.objects.filter(
                make__iexact=work_order.vehicle.make.strip(),
                model__iexact=work_order.vehicle.model.strip(),
            ).values_list("part_id", flat=True)

            self.fields["part"].queryset = (
                Parts.objects.filter(
                    is_active=True,
                    part_id__in=compatible_part_ids,
                ).order_by("description")
            )

            tasks = WorkOrderTasks.objects.filter(
                work_order=work_order
            )

            if user and user.role == "MECHANIC":
                tasks = tasks.filter(mechanic=user)

            self.fields["work_order_task"].queryset = tasks

        else:
            self.fields["part"].queryset = Parts.objects.none()
            self.fields["work_order_task"].queryset = (
                WorkOrderTasks.objects.none()
            )

    def validate_unique(self):
        exclude = self._get_validation_exclusions()
        exclude.add("work_order_task")

        try:
            self.instance.validate_unique(exclude=exclude)
        except forms.ValidationError as error:
            self._update_errors(error)

    def clean(self):
        cleaned_data = super().clean()
        work_order_task = cleaned_data.get("work_order_task")
        part = cleaned_data.get("part")

        if work_order_task and self.work_order:
            if work_order_task.work_order_id != self.work_order.work_order_id:
                self.add_error(
                    "work_order_task",
                    "Η εργασία δεν ανήκει στο συγκεκριμένο δελτίο.",
                )

            if (
                self.user
                and self.user.role == "MECHANIC"
                and work_order_task.mechanic_id != self.user.pk
            ):
                self.add_error(
                    "work_order_task",
                    "Δεν μπορείς να επιλέξεις εργασία άλλου μηχανικού.",
                )

        if part and not part.is_active:
            self.add_error(
                "part",
                "Το συγκεκριμένο ανταλλακτικό δεν είναι ενεργό.",
            )

        return cleaned_data

class PartsImportForm(forms.Form):
    file = forms.FileField(
        label="Αρχείο CSV",
        help_text="Επίλεξε ένα αρχείο CSV με τα ανταλλακτικά."
    )

    def clean_file(self):
        uploaded_file = self.cleaned_data["file"]

        if not uploaded_file.name.lower().endswith(".csv"):
            raise forms.ValidationError(
                "Επιτρέπονται μόνο αρχεία CSV."
            )

        return uploaded_file




class LaborEntryForm(forms.ModelForm):

    class Meta:
        model = LaborEntries
        fields = [
            'work_order_task',
            'mechanic',
            'description',
            'hours',
            'hourly_rate',
        ]

        labels = {
            'work_order_task': 'Τύπος Εργασίας',
            'mechanic': 'Μηχανικός',
            'description': 'Περιγραφή εργασίας',
            'hours': 'Ώρες απασχόλησης',
            'hourly_rate': 'Ωριαία χρέωση (€)',
        }

        widgets = {
            'description': forms.Textarea(attrs={'rows': 3}),
            'hours': forms.NumberInput(
                attrs={'step': 'any', 'min': '0.01'}
            ),
            'hourly_rate': forms.NumberInput(
                attrs={'step': '0.01', 'min': '0'}
            ),
        }

    def __init__(self, *args, work_order=None, user=None, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields['hours'].required = True
        self.fields['mechanic'].required = True
        self.fields['description'].required = True

        self.fields['mechanic'].queryset = AppUsers.objects.filter(
            role='MECHANIC',
            is_active=True
        )

        if user and user.role == "OWNER":
            self.fields['hourly_rate'].required = True
            if work_order and work_order.hourly_rate_snapshot is not None:
                self.fields['hourly_rate'].initial = (
                    work_order.hourly_rate_snapshot
                )

        else:
            self.fields.pop('hourly_rate')

        if work_order:
            tasks = WorkOrderTasks.objects.filter(
                work_order=work_order
            )

            if user and user.role == "MECHANIC":
                tasks = tasks.filter(mechanic=user)

            self.fields['work_order_task'].queryset = tasks

        else:
            self.fields['work_order_task'].queryset = (
                WorkOrderTasks.objects.none()
            )

        if user and user.role == "MECHANIC":
            self.fields.pop('mechanic')


class WorkOrderCompletionForm(forms.ModelForm):

    document_kind = forms.ChoiceField(
        choices=[
            ("", "Επιλέξτε τύπο παραστατικού"),
            ("RECEIPT", "Απόδειξη Παροχής Υπηρεσιών"),
            ("INVOICE", "Τιμολόγιο Παροχής Υπηρεσιών"),
            ("CREDIT_NOTE", "Πιστωτικό Τιμολόγιο"),
            ("OTHER", "Άλλο"),
        ],
        label="Τύπος παραστατικού",
        required=True,
    )

    class Meta:
        model = WorkOrders
        fields = [
            "exit_date",
            "document_kind",
        ]

        labels = {
            "exit_date": "Ημερομηνία και ώρα εξόδου",
        }

        widgets = {
            "exit_date": forms.DateTimeInput(
                attrs={"type": "datetime-local"}
            ),
        }

    def clean_exit_date(self):
        exit_date = self.cleaned_data.get("exit_date")

        if not exit_date:
            raise forms.ValidationError(
                "Η ημερομηνία εξόδου είναι υποχρεωτική."
            )

        if self.instance.entry_date and exit_date < self.instance.entry_date:
            raise forms.ValidationError(
                "Η ημερομηνία εξόδου δεν μπορεί να προηγείται "
                "της ημερομηνίας εισόδου."
            )

        return exit_date


class WorkOrderCancellationForm(forms.ModelForm):

    cancellation_reason = forms.CharField(
        label="Αιτιολογία ακύρωσης",
        required=True,
        max_length=250,
        widget=forms.Textarea(attrs={
            "rows": 4,
            "placeholder": "Γράψε τον λόγο ακύρωσης του δελτίου..."
        }),
    )

    class Meta:
        model = WorkOrders
        fields = ["cancellation_reason"]

    def clean_cancellation_reason(self):
        reason = self.cleaned_data["cancellation_reason"].strip()

        if not reason:
            raise forms.ValidationError(
                "Η αιτιολογία ακύρωσης είναι υποχρεωτική."
            )

        if len(reason) < 5:
            raise forms.ValidationError(
                "Η αιτιολογία πρέπει να έχει τουλάχιστον 5 χαρακτήρες."
            )

        return reason


class ServiceTemplateForm(forms.ModelForm):
    class Meta:
        model = ServiceTemplates
        fields = ["name", "description", "is_active"]
        labels = {
            "name": "Ονομασία προτύπου",
            "description": "Περιγραφή",
            "is_active": "Ενεργό",
        }
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
        }


class ServiceTemplateTaskForm(forms.ModelForm):
    class Meta:
        model = ServiceTemplateTasks
        fields = ["task_description", "default_hours"]
        labels = {
            "task_description": "Περιγραφή εργασίας",
            "default_hours": "Εκτιμώμενες ώρες",
        }


class ServiceTemplatePartForm(forms.ModelForm):
    part = forms.ModelChoiceField(
        queryset=Parts.objects.filter(is_active=True).order_by("description"),
        label="Ανταλλακτικό",
        empty_label="Επίλεξε ανταλλακτικό",
    )

    class Meta:
        model = ServiceTemplateParts
        fields = ["part", "quantity"]
        labels = {
            "part": "Ανταλλακτικό",
            "quantity": "Ποσότητα",
        }


class AppUserEditForm(forms.ModelForm):
    new_password = forms.CharField(
        label="Νέος κωδικός",
        required=False,
        widget=forms.PasswordInput,
        help_text="Άφησέ το κενό αν δεν θέλεις να αλλάξεις τον κωδικό."
    )

    class Meta:
        model = AppUsers
        fields = [
            "username",
            "full_name",
            "email",
            "role",
            "is_active",
        ]
        labels = {
            "username": "Όνομα χρήστη",
            "full_name": "Ονοματεπώνυμο",
            "email": "Email",
            "role": "Ρόλος",
            "is_active": "Ενεργός λογαριασμός",
        }
        widgets = {
            "role": forms.Select(choices=[
                ("OWNER", "Ιδιοκτήτης"),
                ("RECEPTIONIST", "Γραμματεία"),
                ("MECHANIC", "Μηχανικός"),
            ]),
        }

    def save(self, commit=True):
        user = super().save(commit=False)

        new_password = self.cleaned_data.get("new_password")
        if new_password:
            user.set_password(new_password)

        user.updated_at = timezone.now()

        if commit:
            user.save()

        return user


class WorkshopSettingsForm(forms.ModelForm):

    class Meta:
        model = WorkshopSettings
        fields = ["hourly_rate", "vat_rate"]

        labels = {
            "hourly_rate": "Ωριαία χρέωση εργασίας (€)",
            "vat_rate": "Συντελεστής ΦΠΑ",
        }

        widgets = {
            "hourly_rate": forms.NumberInput(attrs={
                "step": "0.01",
                "min": "0.01",
            }),
            "vat_rate": forms.NumberInput(attrs={
                "step": "0.0001",
                "min": "0",
                "max": "1",
            }),
        }

    def clean_hourly_rate(self):
        value = self.cleaned_data["hourly_rate"]

        if value <= 0:
            raise forms.ValidationError(
                "Η ωριαία χρέωση πρέπει να είναι μεγαλύτερη από μηδέν."
            )

        return value

    def clean_vat_rate(self):
        value = self.cleaned_data["vat_rate"]

        if value < 0 or value > 1:
            raise forms.ValidationError(
                "Ο ΦΠΑ πρέπει να είναι μεταξύ 0 και 1."
            )

        return value


from .models import Appointments


class AppointmentForm(forms.ModelForm):

    class Meta:
        model = Appointments
        fields = [
            "vehicle",
            "scheduled_at",
            "expected_end",
            "description",
            "reminder_at",
        ]

        labels = {
            "vehicle": "Όχημα",
            "scheduled_at": "Ημερομηνία και ώρα ραντεβού",
            "expected_end": "Αναμενόμενη ολοκλήρωση",
            "description": "Περιγραφή",
            "reminder_at": "Ημερομηνία και ώρα υπενθύμισης",
        }

        widgets = {
            "scheduled_at": forms.DateTimeInput(
                attrs={"type": "datetime-local", "step": "60"}
            ),
            "expected_end": forms.DateTimeInput(
                attrs={"type": "datetime-local", "step": "60"}
            ),
            "reminder_at": forms.DateTimeInput(
                attrs={"type": "datetime-local", "step": "60"}
            ),
            "description": forms.Textarea(
                attrs={"rows": 3}
            ),
        }

    def clean(self):
        cleaned_data = super().clean()

        scheduled_at = cleaned_data.get("scheduled_at")
        expected_end = cleaned_data.get("expected_end")

        if (
            scheduled_at
            and expected_end
            and expected_end <= scheduled_at
        ):
            self.add_error(
                "expected_end",
                "Η αναμενόμενη ολοκλήρωση πρέπει να είναι "
                "μεταγενέστερη από το ραντεβού."
            )

        return cleaned_data



class EmailNotificationForm(forms.ModelForm):

    class Meta:
        model = EmailNotifications
        fields = [
            "customer",
            "work_order",
            "appointment",
            "recipient_email",
            "subject",
            "body",
        ]

        labels = {
            "customer": "Πελάτης",
            "work_order": "Σχετικό δελτίο εργασίας",
            "appointment": "Σχετικό ραντεβού",
            "recipient_email": "Email παραλήπτη",
            "subject": "Θέμα",
            "body": "Μήνυμα",
        }

        widgets = {
            "body": forms.Textarea(attrs={"rows": 5}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["work_order"].required = False
        self.fields["appointment"].required = False

        self.fields["work_order"].queryset = (
            WorkOrders.objects
            .select_related("vehicle")
            .order_by("-work_order_id")
        )

        self.fields["appointment"].queryset = (
            Appointments.objects
            .select_related("vehicle")
            .order_by("-scheduled_at")
        )

        self.fields["work_order"].label_from_instance = (
            lambda obj: (
                f"Δελτίο #{obj.work_order_id} - "
                f"{obj.vehicle.registration_no}"
            )
        )

        self.fields["appointment"].label_from_instance = (
            lambda obj: (
                f"Ραντεβού #{obj.appointment_id} - "
                f"{obj.vehicle.registration_no} - "
                f"{obj.scheduled_at:%d/%m/%Y %H:%M}"
            )
        )

    def clean(self):
        cleaned_data = super().clean()

        customer = cleaned_data.get("customer")
        work_order = cleaned_data.get("work_order")
        appointment = cleaned_data.get("appointment")

        if customer and work_order:
            if work_order.vehicle.customer_id != customer.customer_id:
                self.add_error(
                    "work_order",
                    "Το δελτίο εργασίας δεν ανήκει στον επιλεγμένο πελάτη."
                )

        if customer and appointment:
            if appointment.vehicle.customer_id != customer.customer_id:
                self.add_error(
                    "appointment",
                    "Το ραντεβού δεν ανήκει στον επιλεγμένο πελάτη."
                )

        return cleaned_data


class PartCompatibilityForm(forms.ModelForm):

    class Meta:
        model = PartCompatibility
        fields = ["part", "make", "model"]

        labels = {
            "part": "Ανταλλακτικό",
            "make": "Μάρκα οχήματος",
            "model": "Μοντέλο οχήματος",
        }

        widgets = {
            "make": forms.TextInput(
                attrs={"placeholder": "π.χ. Toyota"}
            ),
            "model": forms.TextInput(
                attrs={"placeholder": "π.χ. Corolla"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["part"].queryset = (
            Parts.objects.filter(is_active=True)
            .order_by("description")
        )

    def clean(self):
        cleaned_data = super().clean()

        part = cleaned_data.get("part")
        make = cleaned_data.get("make")
        model = cleaned_data.get("model")

        if make:
            cleaned_data["make"] = make.strip()

        if model:
            cleaned_data["model"] = model.strip()

        make = cleaned_data.get("make")
        model = cleaned_data.get("model")

        if part and make and model:
            existing = PartCompatibility.objects.filter(
                part=part,
                make__iexact=make,
                model__iexact=model,
            )

            if self.instance and self.instance.pk:
                existing = existing.exclude(pk=self.instance.pk)

            if existing.exists():
                raise forms.ValidationError(
                    "Η συγκεκριμένη συμβατότητα υπάρχει ήδη."
                )

        return cleaned_data
