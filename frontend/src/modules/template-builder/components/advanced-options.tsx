import { useState } from 'react';
import { Button } from '../../../ui/button';
import type { useBuildActions } from '../hooks/use-build-actions';
import type { BuildChanges, BuildDetail, Decision } from '../types';

const DECISIONS: { id: Decision; label: string }[] = [
  { id: 'new_template', label: 'New template' },
  { id: 'new_version', label: 'New version of an existing one' },
  { id: 'new_variant', label: 'New variant (different style)' },
];
const FIELD = 'min-h-11 w-full rounded-md border border-slate-300 bg-white px-2 text-sm disabled:bg-slate-100';

interface AdvancedOptionsProps {
  build: BuildDetail;
  actions: ReturnType<typeof useBuildActions>;
  editable: boolean;
}

function startingDecision(build: BuildDetail): Decision {
  const saved = build.decision as Decision | null;
  if (saved) return saved;
  const suggested = build.report.match.decision;
  return suggested === 'duplicate' ? 'new_template' : suggested;
}

/** Everything the old Save tab had, for people who want to choose the details themselves. */
export function AdvancedOptions({ build, actions, editable }: AdvancedOptionsProps) {
  const { report } = build;
  const [decision, setDecision] = useState<Decision>(startingDecision(build));
  const [baseId, setBaseId] = useState(String(report.match.base_template_id ?? ''));
  const [label, setLabel] = useState('');
  const [description, setDescription] = useState('');
  const [petitionType, setPetitionType] = useState(build.petition_type ?? report.identity.petition_type ?? '');
  const [jurisdiction, setJurisdiction] = useState(report.identity.jurisdiction ?? '');
  const [language, setLanguage] = useState<'Tamil' | 'English'>(report.identity.language === 'Tamil' ? 'Tamil' : 'English');

  const needsBase = decision !== 'new_template';
  const changes: BuildChanges = {
    decision,
    base_template_id: needsBase && baseId ? Number(baseId) : undefined,
    variant_label: decision === 'new_variant' ? label : undefined,
    variant_description: description || undefined,
    petition_type: petitionType || undefined,
    jurisdiction: jurisdiction || undefined,
    language,
  };
  const saveDisabled = !editable || actions.busy || (needsBase && !baseId) || (decision === 'new_variant' && !label.trim());

  return (
    <div className="flex flex-col gap-2">
      <fieldset disabled={!editable} className="grid gap-2 md:grid-cols-2">
        <legend className="sr-only">Save choices</legend>
        <div className="flex flex-wrap gap-x-4 gap-y-1 md:col-span-2">
          {DECISIONS.map((item) => (
            <label key={item.id} className="flex min-h-11 items-center gap-2 text-sm">
              <input type="radio" name="decision" checked={decision === item.id} onChange={() => setDecision(item.id)} />
              {item.label}
            </label>
          ))}
        </div>
        <label className="text-xs text-slate-600">
          Existing template number (for version or variant)
          <input className={FIELD} inputMode="numeric" disabled={!needsBase} value={baseId} onChange={(event) => setBaseId(event.target.value.replace(/\D/g, ''))} />
        </label>
        <label className="text-xs text-slate-600">
          Variant label (up to 80 letters)
          <input className={FIELD} maxLength={80} disabled={decision !== 'new_variant'} value={label} onChange={(event) => setLabel(event.target.value)} />
        </label>
        <label className="text-xs text-slate-600 md:col-span-2">
          Description (up to 300 letters)
          <input className={FIELD} maxLength={300} value={description} onChange={(event) => setDescription(event.target.value)} />
        </label>
        <label className="text-xs text-slate-600">
          Petition type code
          <input className={FIELD} value={petitionType} onChange={(event) => setPetitionType(event.target.value.toLowerCase().replace(/[^a-z0-9_]/g, '_'))} />
        </label>
        <label className="text-xs text-slate-600">
          Court / jurisdiction
          <input className={FIELD} value={jurisdiction} onChange={(event) => setJurisdiction(event.target.value)} />
        </label>
        <label className="text-xs text-slate-600">
          Language
          <select className={FIELD} value={language} onChange={(event) => setLanguage(event.target.value as 'Tamil' | 'English')}>
            <option value="English">English</option>
            <option value="Tamil">Tamil</option>
          </select>
        </label>
      </fieldset>
      <div className="flex flex-wrap gap-2">
        <Button className="bg-slate-700 hover:bg-slate-800" disabled={!editable || actions.busy} onClick={() => void actions.updatePreview(changes)}>
          Update name
        </Button>
        <Button className="bg-emerald-700 hover:bg-emerald-800" disabled={saveDisabled} onClick={() => void actions.save(changes, 'draft')}>
          Save draft
        </Button>
        <Button className="bg-violet-700 hover:bg-violet-800" disabled={saveDisabled} onClick={() => void actions.save(changes, 'ready_for_legal_review')}>
          Save for legal review
        </Button>
      </div>
    </div>
  );
}
