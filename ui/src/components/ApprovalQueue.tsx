import type { ApprovalRequest } from "../types";
import ConfirmDialog from "./ConfirmDialog";

interface Props {
  approvals: ApprovalRequest[];
  onRespond: (approved: boolean) => void;
}

export default function ApprovalQueue({ approvals, onRespond }: Props) {
  if (approvals.length === 0) {
    return (
      <div className="flex items-center justify-center h-full text-spidy-muted text-sm p-8">
        <div className="text-center">
          <p className="text-xl mb-2">✓</p>
          <p>No pending approvals</p>
          <p className="text-xs mt-1">Tool calls requiring your approval will appear here</p>
        </div>
      </div>
    );
  }

  return (
    <div className="p-3 space-y-3">
      <div className="text-xs text-spidy-muted mb-2">
        {approvals.length} pending approval{approvals.length > 1 ? "s" : ""}
      </div>
      {approvals.map((req, i) => (
        <ConfirmDialog
          key={`${req.tool}-${i}`}
          request={req}
          onApprove={() => onRespond(true)}
          onDeny={() => onRespond(false)}
        />
      ))}
    </div>
  );
}
