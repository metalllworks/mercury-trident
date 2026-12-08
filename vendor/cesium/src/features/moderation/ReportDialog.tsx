import { useState } from 'react';
import { Modal } from '@/components/Modal';
import { supabase } from '@/lib/supabase';
import { useMe } from '@/auth/AuthProvider';
import { friendlyError } from '@/lib/errors';
import { toast } from '@/components/toast';

const REASONS = ['Mean or bullying', 'Inappropriate language', 'Spam', 'Sharing personal info', 'Something else'];

export function ReportDialog({ classId, kind, targetId, onClose }: { classId: string; kind: 'chat' | 'post' | 'reply' | 'user'; targetId: string; onClose: () => void }) {
  const me = useMe();
  const [reason, setReason] = useState(REASONS[0]!);
  const [details, setDetails] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit() {
    setBusy(true);
    const full = details.trim() ? `${reason}: ${details.trim()}` : reason;
    const { error } = await supabase.from('ce_reports').insert({
      class_id: classId, reporter_id: me.id, target_kind: kind, target_id: targetId, reason: full.slice(0, 300),
    });
    setBusy(false);
    if (error) return toast(friendlyError(error), 'error');
    toast('Thanks. Your teacher will review it.', 'success');
    onClose();
  }

  return (
    <Modal open onClose={onClose} label="Report">
      <h2 className="pr-8 text-2xl font-bold">Report to your teacher</h2>
      <p className="mt-1 text-white/70">Only your teacher sees reports.</p>
      <div className="mt-4 flex flex-col gap-2" role="radiogroup" aria-label="Reason">
        {REASONS.map((r) => (
          <label key={r} className="flex cursor-pointer items-center gap-3 rounded-xl border-2 border-white/10 px-3 py-2 hover:border-white/30">
            <input type="radio" name="reason" checked={reason === r} onChange={() => setReason(r)} className="accent-[#e2361f]" />
            {r}
          </label>
        ))}
      </div>
      <textarea className="field mt-3" rows={3} maxLength={250} placeholder="Anything else? (optional)" value={details} onChange={(e) => setDetails(e.target.value)} />
      <div className="mt-5 flex justify-end gap-3">
        <button className="btn-ghost" onClick={onClose}>Cancel</button>
        <button className="btn-danger" onClick={submit} disabled={busy}>{busy ? 'Sending…' : 'Send report'}</button>
      </div>
    </Modal>
  );
}
