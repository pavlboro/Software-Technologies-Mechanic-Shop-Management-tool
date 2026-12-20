from django.db import models,transaction
from django.contrib.auth.models import (AbstractBaseUser,BaseUserManager,)
from django.utils import timezone


class AppUsersManager(BaseUserManager):

    def create_user(self, username, password=None, **extra_fields):
        if not username:
            raise ValueError("Username is required")

        if not password:
            raise ValueError("Password is required")

        now = timezone.now()

        extra_fields.setdefault('created_at', now)
        extra_fields.setdefault('updated_at', now)
        extra_fields.setdefault('is_active', True)

        user = self.model(
            username=username,
            **extra_fields
        )

        user.set_password(password)
        user.save(using=self._db)

        return user

    def create_superuser(self, username, password=None, **extra_fields):
        extra_fields.setdefault('role', 'OWNER')
        extra_fields.setdefault('is_active', True)

        return self.create_user(
            username=username,
            password=password,
            **extra_fields
        )


class AppUsers(AbstractBaseUser):

    user_id = models.BigAutoField(primary_key=True)

    username = models.CharField(
        unique=True,
        max_length=30
    )

    password = models.CharField(
        max_length=128,
        db_column='password_hash'
    )

    full_name = models.CharField(max_length=100)

    email = models.CharField(
        max_length=254,
        blank=True,
        null=True
    )

    role = models.TextField()

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    last_login = models.DateTimeField(
    blank=True,
    null=True
)

    objects = AppUsersManager()

    USERNAME_FIELD = 'username'
    REQUIRED_FIELDS = ['full_name']

    class Meta:
        managed = False
        db_table = 'app_users'

    def __str__(self):
        return self.full_name

    def get_full_name(self):
        return self.full_name

    def get_short_name(self):
        return self.username


class Appointments(models.Model):
    appointment_id = models.BigAutoField(primary_key=True)
    vehicle = models.ForeignKey('Vehicles', models.DO_NOTHING)
    created_by = models.ForeignKey(AppUsers, models.DB_SET_NULL, db_column='created_by', blank=True, null=True)
    scheduled_at = models.DateTimeField()
    expected_end = models.DateTimeField(blank=True, null=True)
    description = models.CharField(max_length=500, blank=True, null=True)
    status = models.TextField()  # This field type is a guess.
    reminder_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'appointments'


class CsvImportBatches(models.Model):
    import_id = models.BigAutoField(primary_key=True)
    imported_by = models.ForeignKey(AppUsers, models.DB_SET_NULL, db_column='imported_by', blank=True, null=True)
    source_filename = models.CharField(max_length=255)
    imported_at = models.DateTimeField()
    rows_read = models.IntegerField()
    rows_inserted = models.IntegerField()
    rows_updated = models.IntegerField()
    rows_failed = models.IntegerField()
    error_report = models.TextField(blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'csv_import_batches'


class Customers(models.Model):
    customer_id = models.BigAutoField(primary_key=True)
    full_name = models.CharField(max_length=100)
    tax_number = models.CharField(unique=True, max_length=9, blank=True, null=True)
    phone = models.CharField(max_length=14)
    email = models.CharField(max_length=254, blank=True, null=True)
    address = models.CharField(max_length=120)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'customers'
    def __str__(self):
        return self.full_name


class EmailNotifications(models.Model):
    notification_id = models.BigAutoField(primary_key=True)
    customer = models.ForeignKey(Customers, models.DO_NOTHING)
    work_order = models.ForeignKey('WorkOrders', models.DB_SET_NULL, blank=True, null=True)
    appointment = models.ForeignKey(Appointments, models.DB_SET_NULL, blank=True, null=True)
    recipient_email = models.CharField(max_length=254)
    subject = models.CharField(max_length=255)
    body = models.TextField()
    status = models.TextField()  # This field type is a guess.
    scheduled_at = models.DateTimeField()
    sent_at = models.DateTimeField(blank=True, null=True)
    error_message = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'email_notifications'



class LaborEntries(models.Model):
    labor_entry_id = models.BigAutoField(primary_key=True)

    work_order = models.ForeignKey(
        'WorkOrders',
        models.DB_CASCADE
    )

    work_order_task = models.ForeignKey(
        'WorkOrderTasks',
        models.DB_CASCADE,
        blank=True,
        null=True
    )

    mechanic = models.ForeignKey(
        AppUsers,
        models.DB_SET_NULL,
        blank=True,
        null=True
    )

    mechanic_name_snapshot = models.CharField(
        max_length=100,
        null=True,
        blank=True
    )

    description = models.CharField(max_length=500)

    hours = models.DecimalField(
        max_digits=7,
        decimal_places=2
    )

    hourly_rate = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        blank=True,
        null=True
    )

    created_at = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'labor_entries'



class PartCompatibility(models.Model):
    pk = models.CompositePrimaryKey('part_id', 'make', 'model')
    part = models.ForeignKey('Parts', models.DB_CASCADE)
    make = models.CharField(max_length=40)
    model = models.CharField(max_length=50)

    class Meta:
        managed = False
        db_table = 'part_compatibility'


class Parts(models.Model):
    part_id = models.BigAutoField(primary_key=True)
    part_code = models.CharField(unique=True, max_length=30)
    description = models.CharField(max_length=100)
    manufacturer = models.CharField(max_length=50, blank=True, null=True)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    is_active = models.BooleanField()
    updated_at = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'parts'
    def __str__(self):
        return self.description


class ServiceTemplateParts(models.Model):
    pk = models.CompositePrimaryKey('template_task', 'part')
    template_task = models.ForeignKey('ServiceTemplateTasks',models.DB_CASCADE)
    part = models.ForeignKey(Parts, models.DO_NOTHING)
    quantity = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        managed = False
        db_table = 'service_template_parts'


class ServiceTemplateTasks(models.Model):
    template_task_id = models.BigAutoField(primary_key=True)
    template = models.ForeignKey('ServiceTemplates', models.DB_CASCADE)
    task_description = models.CharField(max_length=500)
    default_hours = models.DecimalField(max_digits=7, decimal_places=2, blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'service_template_tasks'


class ServiceTemplates(models.Model):
    template_id = models.BigAutoField(primary_key=True)
    name = models.CharField(unique=True, max_length=100)
    description = models.TextField(blank=True, null=True)
    is_active = models.BooleanField()
    created_by = models.ForeignKey(AppUsers, models.DB_SET_NULL, db_column='created_by', blank=True, null=True)
    created_at = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'service_templates'


class Vehicles(models.Model):
    vehicle_id = models.BigAutoField(primary_key=True)
    customer = models.ForeignKey(Customers, models.DO_NOTHING)
    registration_no = models.CharField(unique=True, max_length=12)
    vin = models.CharField(unique=True, max_length=17)
    make = models.CharField(max_length=40)
    model = models.CharField(max_length=50)
    first_registration_date = models.DateField()
    fuel = models.CharField(max_length=20)
    engine_cc = models.IntegerField()
    engine_number = models.CharField(max_length=25, blank=True, null=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'vehicles'
    def __str__(self):
        return f"{self.make} {self.model} ({self.registration_no})"


class WorkOrderTasks(models.Model):
    work_order_task_id = models.BigAutoField(primary_key=True)

    work_order = models.ForeignKey(
        'WorkOrders',
        models.DB_CASCADE
    )

    task_description = models.CharField(max_length=500)

    status = models.CharField(
        max_length=20,
        default='PENDING'
    )

    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    mechanic = models.ForeignKey(
        'AppUsers',
        models.DB_SET_NULL,
        null=True,
        blank=True,
        db_column='mechanic_id',
        related_name='assigned_work_order_tasks'
    )

    mechanic_name_snapshot = models.CharField(
        max_length=100,
        null=True,
        blank=True
    )

    hours_worked = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=0
    )

    estimated_hours = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True
    )

    class Meta:
        managed = False
        db_table = 'work_order_tasks'

    def __str__(self):
        return self.task_description


class WorkOrderMechanics(models.Model):
    work_order_mechanic_id = models.BigAutoField(
        primary_key=True
    )

    work_order = models.ForeignKey(
        "WorkOrders",
        on_delete=models.DO_NOTHING,
        db_column="work_order_id",
        related_name="mechanic_participations",
    )

    mechanic = models.ForeignKey(
        AppUsers,
        on_delete=models.DO_NOTHING,
        db_column="mechanic_id",
        related_name="work_order_participations",
    )

    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = False
        db_table = "work_order_mechanics"
        unique_together = (("work_order", "mechanic"),)

    def __str__(self):
        return (
            f"{self.mechanic.full_name} - "
            f"Δελτίο #{self.work_order.work_order_id}"
        )


class WorkOrderNotes(models.Model):
    note_id = models.BigAutoField(primary_key=True)
    work_order = models.ForeignKey('WorkOrders', models.DB_CASCADE)
    author = models.ForeignKey(AppUsers, models.DB_SET_NULL, blank=True, null=True)
    note_text = models.TextField()
    is_temporary = models.BooleanField()
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'work_order_notes'


class WorkOrderParts(models.Model):
    work_order_part_id = models.BigAutoField(primary_key=True)
    work_order_task = models.ForeignKey('WorkOrderTasks',models.DB_CASCADE,blank=True,null=True)
    work_order = models.ForeignKey('WorkOrders', models.DB_CASCADE)
    part = models.ForeignKey(Parts, models.DO_NOTHING)
    quantity = models.DecimalField(max_digits=10, decimal_places=2)
    unit_price_snapshot = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        managed = False
        db_table = 'work_order_parts'
        unique_together = (('work_order_task', 'part'),)


class WorkOrderPhotos(models.Model):
    photo_id = models.BigAutoField(primary_key=True)
    work_order = models.ForeignKey('WorkOrders', models.DB_CASCADE)
    uploaded_by = models.ForeignKey(AppUsers, models.DB_SET_NULL, db_column='uploaded_by', blank=True, null=True)
    photo_url = models.TextField()
    photo_category = models.CharField(max_length=20)
    caption = models.CharField(max_length=250, blank=True, null=True)
    uploaded_at = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'work_order_photos'


class WorkOrders(models.Model):
    work_order_id = models.BigAutoField(primary_key=True)

    vehicle = models.ForeignKey(
        Vehicles,
        models.DO_NOTHING
    )

    opened_by = models.ForeignKey(
        AppUsers,
        models.DB_SET_NULL,
        db_column='opened_by',
        blank=True,
        null=True
    )

    entry_date = models.DateTimeField()
    exit_date = models.DateTimeField(
        blank=True,
        null=True
    )

    odometer_km = models.IntegerField()

    odometer_reason = models.CharField(
        max_length=250,
        blank=True,
        null=True
    )

    customer_complaint = models.CharField(max_length=500)

    diagnosis = models.TextField(
        blank=True,
        null=True
    )

    status = models.TextField()

    document_kind = models.TextField(
        blank=True,
        null=True
    )

    document_number = models.CharField(
        max_length=20,
        blank=True,
        null=True
    )

    # Στοιχεία ακύρωσης
    cancellation_reason = models.CharField(
        max_length=250,
        blank=True,
        null=True
    )

    cancelled_by = models.ForeignKey(
        AppUsers,
        models.DB_SET_NULL,
        db_column='cancelled_by',
        blank=True,
        null=True,
        related_name='cancelled_work_orders'
    )

    hourly_rate_snapshot = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        blank=True,
        null=True
    )

    vat_rate_snapshot = models.DecimalField(
        max_digits=5,
        decimal_places=4,
        blank=True,
        null=True
    )

    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'work_orders'

class WorkshopSettings(models.Model):
    settings_id = models.SmallIntegerField(primary_key=True)

    hourly_rate = models.DecimalField(
        max_digits=10,
        decimal_places=2
    )

    vat_rate = models.DecimalField(
        max_digits=5,
        decimal_places=4
    )

    updated_by = models.ForeignKey(
        'AppUsers',
        models.SET_NULL,
        db_column='updated_by',
        null=True,
        blank=True
    )

    updated_at = models.DateTimeField(
        null=True,
        blank=True
    )

    class Meta:
        managed = False
        db_table = 'workshop_settings'

class DocumentSequences(models.Model):
    document_sequence_id = models.BigAutoField(primary_key=True)
    document_kind = models.CharField(max_length=30)
    document_year = models.IntegerField()
    last_number = models.IntegerField(default=0)

    class Meta:
        managed = False
        db_table = "document_sequences"
        unique_together = (
            ("document_kind", "document_year"),
        )

    def __str__(self):
        return (
            f"{self.document_kind} - "
            f"{self.document_year}: {self.last_number}"
        )