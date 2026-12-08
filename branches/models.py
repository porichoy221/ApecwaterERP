from django.db import models


class Branch(models.Model):
    """A physical location of Apec Water (head branch or sub-branch).

    Almost every other table in the system (stock, sales, expenses...) will
    point to a Branch. That is what keeps each branch's data separate and lets
    us add more branches later without changing any code.
    """

    name = models.CharField(max_length=100, unique=True)
    code = models.CharField(
        max_length=10, unique=True,
        help_text="Short code used in invoice numbers, e.g. HB, SB1.",
    )
    address = models.TextField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    is_head = models.BooleanField(default=False, help_text="Tick for the head branch.")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-is_head', 'name']
        constraints = [
            # Database-level rule: there can be only ONE head branch.
            models.UniqueConstraint(
                fields=['is_head'], condition=models.Q(is_head=True),
                name='only_one_head_branch',
            ),
        ]

    def __str__(self):
        return self.name
