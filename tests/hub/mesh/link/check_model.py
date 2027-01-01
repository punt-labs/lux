"""Run from the checkout root with Python and a ProB executable as argument."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path


@dataclass(frozen=True)
class LinkModel:
    """Check one Z source or a single mutation confined to one operation."""

    probcli: str
    source: str

    def mutate(
        self, operation: str, predicate: str, replacement: str = ""
    ) -> LinkModel:
        header = r"\begin{schema}{" + operation + "}"
        before, rest = self.source.split(header)
        body, after = rest.split(r"\end{schema}", 1)
        lines = body.splitlines(keepends=True)
        index = lines.index(f" {predicate} \\\\\n")
        lines[index] = f" {replacement} \\\\\n" if replacement else ""
        source = before + header + "".join(lines) + r"\end{schema}" + after
        return replace(self, source=source)

    def require(self, name: str, args: list[str], *markers: str) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / (name + ".tex")
            path.write_text(self.source)
            result = subprocess.run(
                [self.probcli, str(path), *args, "-p", "MAXINT", "4"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=45,
                check=False,
            )
        output = result.stdout
        # ProB reports reaching the forbidden goal as a diagnostic on stderr.
        expected_errors = int("Found GOAL" in markers)
        if (
            result.returncode
            or output.lower().count("error occurred") != expected_errors
            or (expected_errors and "! goal_found" not in output)
            or any(marker not in output for marker in markers)
        ):
            raise RuntimeError(f"{name}: expected {markers}\n{output}")
        evidence = output.partition("*** TRACE")[2].split("!", 1)[0].strip()
        if not evidence:
            prefixes = ("States analysed", "Transitions fired", "CTL Witness")
            evidence = " ".join(
                line for line in output.splitlines() if line.startswith(prefixes)
            )
        sys.stdout.write(f"PASS {name}: {evidence}\n")

    def witness(self, name: str, formula: str) -> None:
        self.require(name, ["-ctlformula", formula], "CTL Formula TRUE.", "CTL Witness")

    def check_event(self, event: str, consent: str, args: list[str]) -> None:
        bad = (
            f"EF EX[{event}] {{consent/={consent} or binding/=stale "
            "or live/={} or pending/={}}"
        )
        self.witness(f"{event}_safety", f"not({bad})")
        if consent == "on":
            withdrawal = self.mutate(event, "consent' = consent", "consent' = off")
            withdrawal.witness(f"{event}_lost_consent", bad)

        # Retire a live and a pending task together. Free one token, require a
        # fresh introduction, then finish the old task after its replacement.
        self.witness(
            event,
            "EF ({live={attemptA} & pending={attemptB}} & "
            f"EX[{event}] ({{consent={consent} & binding=stale & "
            "retired={attemptA,attemptB} & live={} & pending={}} & "
            "EX[Finish(attemptA)] (not(EX[Start(attemptA)] true) & "
            "EX[Introduce] EX[Start(attemptA)] EX[Admit(attemptA)] "
            "EX[Finish(attemptB)] {live={attemptA}})))",
        )
        for field in ("pending", "live"):
            mutant = self.mutate(event, rf"{field}' = \emptyset", f"{field}' = {field}")
            mutant.require(f"{event}_{field}", args, "Found GOAL", f": {event}\n")

    def verify(self) -> None:
        goal = self.source.split("-goal '", 1)[1].split("'", 1)[0]
        args = ["-model_check", "-goal", goal]
        self.require(
            "original",
            args,
            "ALL OPERATIONS COVERED",
            "No counter example found. ALL states visited.",
        )
        late = self.mutate("Admit", r"a? \in pending")
        late.require("late", args, "Found GOAL", ": Admit(")
        # ProB may choose another invalidation first in its shortest trace.
        late.witness(
            "withdraw_then_late",
            "EF ({pending={attemptA}} & EX[Withdraw] EX[Introduce] "
            "EX[Admit(attemptA)] {attemptA:live & attemptA:retired})",
        )
        duplicate = self.mutate("Admit", r"live = \emptyset")
        duplicate.require(
            "duplicate", args, "Found GOAL", ": Admit(attemptA)", ": Admit(attemptB)"
        )
        self.check_event("Withdraw", "off", args)
        self.check_event("Expire", "on", args)
        self.check_event("BindingChange", "on", args)


def check_model(probcli: str) -> None:
    """Prove safety and require the intended counterexamples in damaged models."""
    LinkModel(probcli, Path("docs/specs/room_link.tex").read_text()).verify()


if __name__ == "__main__":
    check_model(sys.argv[1])
