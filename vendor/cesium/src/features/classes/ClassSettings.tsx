import { useState, type ReactNode } from 'react';
import { useNavigate } from 'react-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import clsx from 'clsx';
import { supabase } from '@/lib/supabase';
import { useMe } from '@/auth/AuthProvider';
import { friendlyError } from '@/lib/errors';
import { toast } from '@/components/toast';
import { ConfirmDialog } from '@/components/Modal';
import { ClassThumb, CLASS_THEMES } from '@/components/Thumbs';
import { CLASS_PALETTE } from '@/lib/colors';
import type { ClassWithTeacher, GradeCategory, GradingPeriod } from '@/lib/types';
import { Spinner } from '@/components/Spinner';
import { X } from 'lucide-react';
import { Ico } from '@/components/icons';

function Section({ title, children, desc }: { title: string; desc?: string; children: ReactNode }) {
  return (
    <section className="card min-w-0 p-5 sm:p-7">
      <h2 className="text-2xl font-bold">{title}</h2>
      {desc && <p className="mt-1 text-white/60">{desc}</p>}
      <div className="mt-5">{children}</div>
    </section>
  );
}

export function ClassSettings({ cls }: { cls: ClassWithTeacher }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const me = useMe();
  const [name, setName] = useState(cls.name);
  const [period, setPeriod] = useState(cls.period);
  const [weighted, setWeighted] = useState(cls.is_weighted);
  const [theme, setTheme] = useState(cls.theme);
  const [color, setColor] = useState(cls.color);
  const [chat, setChat] = useState(cls.chat_enabled);
  const [studentsPost, setStudentsPost] = useState(cls.students_can_post);
  const [words, setWords] = useState(cls.banned_words.join(', '));
  const [saving, setSaving] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [confirm, setConfirm] = useState<'archive' | 'delete' | 'code' | null>(null);
  const [busy, setBusy] = useState(false);

  const refresh = () => qc.invalidateQueries({ queryKey: ['my-classes'] });

  async function save() {
    setSaving(true);
    const { error } = await supabase
      .from('ce_classes')
      .update({
        name: name.trim(), period: period.trim(), is_weighted: weighted, theme, color,
        chat_enabled: chat, students_can_post: studentsPost,
        banned_words: words.split(',').map((w) => w.trim()).filter(Boolean),
      })
      .eq('id', cls.id);
    setSaving(false);
    if (error) return toast(friendlyError(error), 'error');
    toast('Class saved', 'success');
    void refresh();
  }

  async function uploadBanner(file: File) {
    if (file.size > 5 * 1024 * 1024) return toast('Images must be under 5 MB.', 'error');
    setUploading(true);
    const ext = (file.name.split('.').pop() ?? 'png').toLowerCase().replace(/[^a-z0-9]/g, '');
    const path = `${me.id}/${cls.id}-${Date.now()}.${ext}`;
    const up = await supabase.storage.from('ce-class-banners').upload(path, file, { contentType: file.type, upsert: false });
    if (up.error) {
      setUploading(false);
      return toast(friendlyError(up.error), 'error');
    }
    const url = supabase.storage.from('ce-class-banners').getPublicUrl(path).data.publicUrl;
    const { error } = await supabase.from('ce_classes').update({ banner_url: url }).eq('id', cls.id);
    setUploading(false);
    if (error) return toast(friendlyError(error), 'error');
    void refresh();
  }

  return (
    <div className="grid gap-6 xl:grid-cols-2">
      <Section title="Class details">
        <div className="grid gap-4 sm:grid-cols-[1fr_140px]">
          <div>
            <label className="label" htmlFor="cs-name">Classroom name</label>
            <input id="cs-name" className="field" value={name} maxLength={60} onChange={(e) => setName(e.target.value)} />
          </div>
          <div>
            <label className="label" htmlFor="cs-period">Period</label>
            <input id="cs-period" className="field" value={period} maxLength={12} onChange={(e) => setPeriod(e.target.value)} />
          </div>
        </div>
        <label className="mt-4 flex items-center gap-3">
          <input type="checkbox" checked={weighted} onChange={(e) => setWeighted(e.target.checked)} className="h-5 w-5 accent-[#e2361f]" />
          AP / Dual Credit (weighted GPA)
        </label>
        <p className="label mt-5">Thumbnail</p>
        <ClassThumb color={color} theme={theme} name={name || 'Class'} bannerUrl={cls.banner_url} className="aspect-[348/150] w-full max-w-md rounded-xl" />
        <div className="mt-3 flex flex-wrap gap-2" role="radiogroup" aria-label="Thumbnail art">
          {CLASS_THEMES.map((t) => (
            <button key={t} role="radio" aria-checked={theme === t} onClick={() => setTheme(t)} className={clsx('rounded-lg border-2 p-0.5', theme === t ? 'border-white' : 'border-transparent')}>
              <ClassThumb color={color} theme={t} name="" showName={false} className="h-10 w-14 rounded-md" />
            </button>
          ))}
        </div>
        <div className="mt-3 flex flex-wrap gap-2" role="radiogroup" aria-label="Class color">
          {CLASS_PALETTE.map((c) => (
            <button key={c} role="radio" aria-checked={color === c} aria-label={c} onClick={() => setColor(c)} className={clsx('h-9 w-9 rounded-full border', color === c ? 'border-white' : 'border-transparent')} style={{ background: c }} />
          ))}
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <label className="btn-ghost btn-sm cursor-pointer">
            {uploading ? <Spinner size={16} /> : 'Upload banner image'}
            <input type="file" accept="image/png,image/jpeg,image/gif,image/webp" className="sr-only" onChange={(e) => e.target.files?.[0] && uploadBanner(e.target.files[0])} />
          </label>
          {cls.banner_url && (
            <button className="btn-ghost btn-sm" onClick={async () => {
              const { error } = await supabase.from('ce_classes').update({ banner_url: null }).eq('id', cls.id);
              if (error) toast(friendlyError(error), 'error');
              void refresh();
            }}>Remove banner</button>
          )}
        </div>
      </Section>

      <Section title="Chat & stream" desc="Everything students post is filtered for profanity and visible to you.">
        <label className="flex items-center gap-3">
          <input type="checkbox" checked={chat} onChange={(e) => setChat(e.target.checked)} className="h-5 w-5 accent-[#e2361f]" />
          Students can use class chat
        </label>
        <label className="mt-3 flex items-center gap-3">
          <input type="checkbox" checked={studentsPost} onChange={(e) => setStudentsPost(e.target.checked)} className="h-5 w-5 accent-[#e2361f]" />
          Students can create posts in the stream (they can always reply)
        </label>
        <label className="label mt-5" htmlFor="cs-words">Extra blocked words (comma separated)</label>
        <textarea id="cs-words" className="field" rows={3} value={words} onChange={(e) => setWords(e.target.value)} placeholder="e.g. skibidi, sus" />
      </Section>

      <div className="xl:col-span-2 flex justify-end">
        <button className="btn-primary px-8" onClick={save} disabled={saving}>{saving ? 'Saving…' : 'Save changes'}</button>
      </div>

      <GradingSetup classId={cls.id} />

      <Section title="Class code & danger zone">
        <p className="text-white/70">Current code: <span className="text-xl font-bold text-cs-soft">{cls.code}</span></p>
        <div className="mt-4 flex flex-wrap gap-3">
          <button className="btn-ghost" onClick={() => setConfirm('code')}>Make a new code</button>
          <button className="btn-ghost" onClick={() => setConfirm('archive')}>Archive class</button>
          <button className="btn-danger" onClick={() => setConfirm('delete')}>Delete class</button>
        </div>
      </Section>

      <ConfirmDialog
        open={confirm === 'code'}
        title="Make a new class code?"
        body="The old code stops working. Students already in the class stay in it."
        confirmLabel="New code"
        busy={busy}
        onClose={() => setConfirm(null)}
        onConfirm={async () => {
          setBusy(true);
          const { data, error } = await supabase.rpc('ce_regenerate_class_code', { p_class: cls.id });
          setBusy(false);
          setConfirm(null);
          if (error) return toast(friendlyError(error), 'error');
          toast(`New code: ${data}`, 'success');
          void refresh();
        }}
      />
      <ConfirmDialog
        open={confirm === 'archive'}
        title="Archive this class?"
        body="It disappears from everyone's class list. Data is kept."
        confirmLabel="Archive"
        busy={busy}
        onClose={() => setConfirm(null)}
        onConfirm={async () => {
          setBusy(true);
          const { error } = await supabase.from('ce_classes').update({ archived_at: new Date().toISOString() }).eq('id', cls.id);
          setBusy(false);
          setConfirm(null);
          if (error) return toast(friendlyError(error), 'error');
          await refresh();
          navigate('/classes');
        }}
      />
      <ConfirmDialog
        open={confirm === 'delete'}
        title="Delete this class forever?"
        body="This permanently deletes the class, its assignments, grades, chat and stream. This cannot be undone."
        confirmLabel="Delete forever"
        danger
        busy={busy}
        onClose={() => setConfirm(null)}
        onConfirm={async () => {
          setBusy(true);
          const { error } = await supabase.from('ce_classes').delete().eq('id', cls.id);
          setBusy(false);
          setConfirm(null);
          if (error) return toast(friendlyError(error), 'error');
          await refresh();
          navigate('/classes');
        }}
      />
    </div>
  );
}

function GradingSetup({ classId }: { classId: string }) {
  const qc = useQueryClient();
  const data = useQuery({
    queryKey: ['grading-setup', classId],
    queryFn: async () => {
      const [c, p] = await Promise.all([
        supabase.from('ce_grade_categories').select('*').eq('class_id', classId).order('position'),
        supabase.from('ce_grading_periods').select('*').eq('class_id', classId).order('position'),
      ]);
      if (c.error) throw c.error;
      if (p.error) throw p.error;
      return { cats: c.data, periods: p.data };
    },
  });
  const [cats, setCats] = useState<GradeCategory[] | null>(null);
  const [periods, setPeriods] = useState<GradingPeriod[] | null>(null);
  const [saving, setSaving] = useState(false);
  const c = cats ?? data.data?.cats ?? [];
  const p = periods ?? data.data?.periods ?? [];
  const total = c.reduce((s, x) => s + Number(x.weight || 0), 0);

  async function save() {
    setSaving(true);
    try {
      const existingCats = new Set(data.data?.cats.map((x) => x.id));
      const keepCats = new Set(c.filter((x) => !x.id.startsWith('new-')).map((x) => x.id));
      for (const id of existingCats) if (!keepCats.has(id)) {
        const r = await supabase.from('ce_grade_categories').delete().eq('id', id);
        if (r.error) throw r.error;
      }
      for (const [i, x] of c.entries()) {
        const row = { class_id: classId, name: x.name.trim() || 'Category', weight: Number(x.weight) || 0, drop_lowest: Number(x.drop_lowest) || 0, position: i };
        const r = x.id.startsWith('new-')
          ? await supabase.from('ce_grade_categories').insert(row)
          : await supabase.from('ce_grade_categories').update(row).eq('id', x.id);
        if (r.error) throw r.error;
      }
      const existingP = new Set(data.data?.periods.map((x) => x.id));
      const keepP = new Set(p.filter((x) => !x.id.startsWith('new-')).map((x) => x.id));
      for (const id of existingP) if (!keepP.has(id)) {
        const r = await supabase.from('ce_grading_periods').delete().eq('id', id);
        if (r.error) throw r.error;
      }
      for (const [i, x] of p.entries()) {
        if (!x.starts_on || !x.ends_on || x.ends_on < x.starts_on) throw new Error(`${x.name || 'A grading period'} needs a valid start and end date.`);
        const row = { class_id: classId, name: x.name.trim() || `Term ${i + 1}`, starts_on: x.starts_on, ends_on: x.ends_on, position: i };
        const r = x.id.startsWith('new-')
          ? await supabase.from('ce_grading_periods').insert(row)
          : await supabase.from('ce_grading_periods').update(row).eq('id', x.id);
        if (r.error) throw r.error;
      }
      toast('Grading setup saved', 'success');
      setCats(null);
      setPeriods(null);
      await qc.invalidateQueries({ queryKey: ['grading-setup', classId] });
      void qc.invalidateQueries({ queryKey: ['gradebook', classId] });
    } catch (e) {
      toast(friendlyError(e), 'error');
    } finally {
      setSaving(false);
    }
  }

  if (data.isLoading) return <Section title="Grading"><Spinner /></Section>;

  return (
    <Section title="Grading" desc="Categories are weighted like Skyward. Weights should add up to 100%.">
      <div className="overflow-x-auto">
        <table className="w-full min-w-[480px] text-left">
          <thead className="text-sm text-white/60">
            <tr><th className="pb-2">Category</th><th className="pb-2">Weight %</th><th className="pb-2">Drop lowest</th><th /></tr>
          </thead>
          <tbody>
            {c.map((x, i) => (
              <tr key={x.id}>
                <td className="py-1 pr-2"><input className="field py-1.5" value={x.name} maxLength={40} onChange={(e) => setCats(c.map((y, j) => (j === i ? { ...y, name: e.target.value } : y)))} aria-label="Category name" /></td>
                <td className="py-1 pr-2"><input type="number" min={0} max={100} className="field w-24 py-1.5" value={x.weight} onChange={(e) => setCats(c.map((y, j) => (j === i ? { ...y, weight: Number(e.target.value) } : y)))} aria-label="Weight" /></td>
                <td className="py-1 pr-2"><input type="number" min={0} max={10} className="field w-20 py-1.5" value={x.drop_lowest} onChange={(e) => setCats(c.map((y, j) => (j === i ? { ...y, drop_lowest: Number(e.target.value) } : y)))} aria-label="Drop lowest" /></td>
                <td><button className="px-2 text-white/50 hover:text-red-300" onClick={() => setCats(c.filter((_, j) => j !== i))} aria-label="Remove category"><Ico icon={X} /></button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-2 flex items-center justify-between">
        <button className="btn-ghost btn-sm" onClick={() => setCats([...c, { id: `new-${Date.now()}`, class_id: classId, name: 'New category', weight: 0, drop_lowest: 0, position: c.length }])}>+ Category</button>
        <span className={clsx('text-sm font-bold', Math.round(total) === 100 ? 'text-green-300' : 'text-amber-300')}>Total: {total}%</span>
      </div>

      <h3 className="mt-8 text-lg font-bold">Grading periods</h3>
      <div className="mt-2 space-y-2">
        {p.map((x, i) => (
          <div key={x.id} className="flex flex-wrap items-center gap-2">
            <input className="field w-28 py-1.5" value={x.name} maxLength={30} onChange={(e) => setPeriods(p.map((y, j) => (j === i ? { ...y, name: e.target.value } : y)))} aria-label="Period name" />
            <input type="date" className="field w-auto py-1.5" value={x.starts_on} onChange={(e) => setPeriods(p.map((y, j) => (j === i ? { ...y, starts_on: e.target.value } : y)))} aria-label="Starts" />
            <span className="text-white/50">to</span>
            <input type="date" className="field w-auto py-1.5" value={x.ends_on} onChange={(e) => setPeriods(p.map((y, j) => (j === i ? { ...y, ends_on: e.target.value } : y)))} aria-label="Ends" />
            <button className="px-2 text-white/50 hover:text-red-300" onClick={() => setPeriods(p.filter((_, j) => j !== i))} aria-label="Remove period"><Ico icon={X} /></button>
          </div>
        ))}
      </div>
      <button className="btn-ghost btn-sm mt-2" onClick={() => setPeriods([...p, { id: `new-${Date.now()}`, class_id: classId, name: `T${p.length + 1}`, starts_on: '', ends_on: '', position: p.length }])}>+ Period</button>
      <div className="mt-6 flex justify-end">
        <button className="btn-primary" onClick={save} disabled={saving || (!cats && !periods)}>{saving ? 'Saving…' : 'Save grading setup'}</button>
      </div>
    </Section>
  );
}
