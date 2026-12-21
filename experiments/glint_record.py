"""Profile selective rectangular light integration against Relay and full Signal."""

from . import glint_shader, quota_record, signal_record
from .halo_run import write

if __name__ == "__main__":
    a = signal_record.arguments(__doc__)
    report = signal_record.profile(
        a.base, a.alloy, a.finish, a.dest, a.render, tuple(quota_record.BUDGETS),
        glint_shader.VARIANTS, glint_shader.source,
    )
    write(a.output, report)
