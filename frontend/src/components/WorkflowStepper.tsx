import type { SupportedLanguage } from "../types/intake";
import type { WorkflowState } from "../types/validation";

interface WorkflowStepperProps {
  workflowState?: WorkflowState | null;
  consentGranted: boolean;
  language: SupportedLanguage;
}

const STEPS = [
  { key: "consent", en: "Consent", hi: "सहमति" },
  { key: "interview", en: "Interview", hi: "साक्षात्कार" },
  { key: "review", en: "Review", hi: "समीक्षा" },
  { key: "confirmation", en: "Confirmation", hi: "पुष्टि" },
  { key: "officer", en: "Officer Review", hi: "अधिकारी समीक्षा" },
  { key: "case", en: "Case Registered", hi: "केस पंजीकृत" },
] as const;

function resolveActiveIndex(
  workflowState: WorkflowState | null | undefined,
  consentGranted: boolean,
): number {
  if (!consentGranted) return 0;
  switch (workflowState) {
    case "CASE_COMMITTED":
    case "CASE_VERIFIED":
      return 5;
    case "PENDING_OFFICER_APPROVAL":
    case "OFFICER_APPROVED":
    case "OFFICER_REJECTED":
      return 4;
    case "CANDIDATE_CONFIRMED":
      return 3;
    case "VALIDATED":
    case "SERVICE_ROUTED":
    case "CORRECTION_REQUIRED":
      return 2;
    case "INTAKE_IN_PROGRESS":
    default:
      return 1;
  }
}

/**
 * Read-only visual progress indicator derived strictly from existing workflow state.
 * Never introduces new states or allows navigation to unauthorized stages.
 */
export function WorkflowStepper({
  workflowState,
  consentGranted,
  language,
}: WorkflowStepperProps) {
  const isHindi = language === "hi";
  const activeIdx = resolveActiveIndex(workflowState, consentGranted);

  return (
    <nav className="vf-stepper" aria-label={isHindi ? "प्रक्रिया प्रगति" : "Intake workflow progress"}>
      <ol className="vf-stepper-list">
        {STEPS.map((step, idx) => {
          const status =
            idx < activeIdx ? "done" : idx === activeIdx ? "current" : "upcoming";
          return (
            <li
              key={step.key}
              className={`vf-step vf-step-${status}`}
              aria-current={status === "current" ? "step" : undefined}
            >
              <span className="vf-step-dot" aria-hidden="true">
                {status === "done" ? "✓" : idx + 1}
              </span>
              <span className="vf-step-label">{isHindi ? step.hi : step.en}</span>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
