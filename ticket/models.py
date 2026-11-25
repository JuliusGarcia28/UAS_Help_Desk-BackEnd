import uuid
from decimal import Decimal

from django.conf import settings
from django.db import IntegrityError, models, transaction
from django.db.models import Max
from django.db.models.functions import Cast, Substr
from django.utils import timezone

from asset.models import Asset


STATUS_CHOICES = (
    (1, "Abierto"),
    (2, "En proceso"),
    (3, "Resuelto"),
)

SOURCE_CHOICES = (
    ("manual", "Manual"),
    ("ai", "IA"),
)

RESOLVED = 3

# Campos cuyo cambio genera un registro en TicketHistory
TRACKED_FIELDS = ("status", "priority")

CODE_RETRIES = 5

CATEGORY_CHOICES = (
    ("Hardware", "Hardware"),
    ("Software", "Software"),
    ("Network", "Network"),
    ("Access", "Access"),
    ("Other", "Other"),
)


class Ticket(models.Model):

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )

    code = models.CharField(
        max_length=20,
        unique=True,
        blank=True,
        null=True
    )

    description = models.TextField()

    category = models.CharField(
        max_length=50,
        choices=CATEGORY_CHOICES,
        default="Other"
    )

    diagnosis = models.TextField(
        blank=True,
        null=True
    )

    resolution = models.TextField(
        blank=True,
        null=True
    )

    priority = models.PositiveSmallIntegerField(
        default=2
    )

    status = models.SmallIntegerField(
        default=1,
        choices=STATUS_CHOICES
    )

    source = models.CharField(
        max_length=20,
        choices=SOURCE_CHOICES,
        default="manual"
    )

    cliente = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="tickets_creados",
        on_delete=models.CASCADE
    )

    technician = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="tickets_asignados",
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )

    asset = models.ForeignKey(
        Asset,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    finished_at = models.DateTimeField(
        null=True,
        blank=True
    )

    resolution_time = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True
    )

    class Meta:
        indexes = [
            models.Index(fields=["status"], name="ticket_status_idx"),
            models.Index(fields=["created_at"], name="ticket_created_at_idx"),
        ]

    def __str__(self):
        return self.code or str(self.id)

    # ==========================================
    # ESTADO ORIGINAL (evita consultas extra al guardar)
    # ==========================================

    @classmethod
    def from_db(cls, db, field_names, values):
        instance = super().from_db(db, field_names, values)
        instance._remember_original()
        return instance

    def _remember_original(self):
        self._original = {
            field: self.__dict__[field]
            for field in TRACKED_FIELDS
            if field in self.__dict__
        }

    def _get_original(self):
        original = getattr(self, "_original", None)

        if original is None or len(original) != len(TRACKED_FIELDS):
            original = (
                Ticket.objects
                .filter(pk=self.pk)
                .values(*TRACKED_FIELDS)
                .first()
            )

        return original

    @staticmethod
    def _next_code():
        last_number = (
            Ticket.objects
            .filter(code__regex=r"^TK-[0-9]+$")
            .annotate(
                number=Cast(Substr("code", 4), models.IntegerField())
            )
            .aggregate(max_number=Max("number"))["max_number"]
        ) or 0

        return f"TK-{last_number + 1:03d}"

    # ==========================================
    # GUARDADO
    # ==========================================

    def save(self, *args, **kwargs):

        creating = self._state.adding
        original = None if creating else self._get_original()
        old_status = original["status"] if original else None

        # ------------------------------------------
        # FECHA DE CIERRE Y TIEMPO DE RESOLUCIÓN
        # ------------------------------------------

        if self.status == RESOLVED and old_status != RESOLVED:
            # Se resuelve (o se crea ya resuelto)
            self.finished_at = timezone.now()

        elif self.status != RESOLVED and old_status == RESOLVED:
            # Se reabre
            self.finished_at = None
            self.resolution_time = None

        if self.status == RESOLVED and self.finished_at:
            started_at = self.created_at or self.finished_at
            hours = (self.finished_at - started_at).total_seconds() / 3600
            self.resolution_time = Decimal(str(round(hours, 2)))

        update_fields = kwargs.get("update_fields")

        if update_fields is not None and "status" in update_fields:
            kwargs["update_fields"] = {
                *update_fields, "finished_at", "resolution_time"
            }

        with transaction.atomic():

            # ------------------------------------------
            # HISTORIAL: snapshot del estado anterior
            # ------------------------------------------

            if original and any(
                original[field] != getattr(self, field)
                for field in TRACKED_FIELDS
            ):
                create_ticket_snapshot(
                    self,
                    status=original["status"],
                    priority=original["priority"],
                    user=getattr(self, "_changed_by", None),
                    reason="update",
                )

            # ------------------------------------------
            # GUARDAR (con código único TK-NNN al crear)
            # ------------------------------------------

            if creating and not self.code:
                self._save_with_new_code(*args, **kwargs)
            else:
                super().save(*args, **kwargs)

        self._remember_original()

    def _save_with_new_code(self, *args, **kwargs):
        """
        Asigna el siguiente código disponible. Si otra petición tomó el
        mismo código en paralelo, reintenta con el siguiente.
        """
        for attempt in range(CODE_RETRIES):

            self.code = self._next_code()

            try:
                with transaction.atomic():
                    super().save(*args, **kwargs)
                return

            except IntegrityError:
                code_taken = Ticket.objects.filter(code=self.code).exists()

                if not code_taken or attempt == CODE_RETRIES - 1:
                    self.code = None
                    raise


class TicketHistory(models.Model):

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )

    ticket = models.ForeignKey(
        Ticket,
        related_name="history",
        on_delete=models.CASCADE
    )

    status = models.SmallIntegerField()

    priority = models.PositiveSmallIntegerField()

    category = models.CharField(
        max_length=50,
        blank=True,
        null=True
    )

    diagnosis = models.TextField(
        blank=True,
        null=True
    )

    technician_id = models.UUIDField(
        null=True,
        blank=True
    )

    technician_email = models.EmailField(
        null=True,
        blank=True
    )

    changed_by_id = models.UUIDField(
        null=True,
        blank=True
    )

    changed_by_email = models.EmailField(
        null=True,
        blank=True
    )

    change_reason = models.CharField(
        max_length=255,
        blank=True,
        null=True
    )

    change_date = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        ordering = ["-change_date"]


def create_ticket_snapshot(ticket, status, priority, user=None, reason="update"):

    return TicketHistory.objects.create(
        ticket_id=ticket.id,
        status=status,
        priority=priority,
        changed_by_id=user.id if user else None,
        changed_by_email=user.email if user else None,
        change_reason=reason
    )
