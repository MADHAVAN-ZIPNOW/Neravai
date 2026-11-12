import { useState } from 'react';
import { errorMessage } from '../../../lib/api-client';
import { templateBuilderApi } from '../services/template-builder-api';
import type { BuildChanges, SaveStatus } from '../types';

interface ActionOptions {
  buildId: number;
  templateId: number | null;
  /** Called after any change so lists and the open build are refetched. */
  onChanged: () => void;
  /** Called after the build was discarded (the review panel should close). */
  onDiscarded: () => void;
}

/** Every button on the Save tab: runs the call, keeps one message and one error. */
export function useBuildActions({ buildId, templateId, onChanged, onDiscarded }: ActionOptions) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [published, setPublished] = useState<string | null>(null);

  async function run(work: () => Promise<string | null>) {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      setMessage(await work());
      onChanged();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return {
    busy,
    published,
    message,
    error,
    updatePreview: (changes: BuildChanges) =>
      run(async () => {
        await templateBuilderApi.update(buildId, changes);
        return 'Choices updated.';
      }),
    save: (changes: BuildChanges, status: SaveStatus) =>
      run(async () => {
        await templateBuilderApi.update(buildId, changes);
        const result = await templateBuilderApi.save(buildId, status);
        return `Saved as ${result.template_name} v${result.version} (${result.status.replace(/_/g, ' ')}).`;
      }),
    retry: () =>
      run(async () => {
        await templateBuilderApi.retry(buildId);
        return 'Trying again.';
      }),
    discard: () =>
      run(async () => {
        await templateBuilderApi.discard(buildId);
        onDiscarded();
        return null;
      }),
    publish: () =>
      run(async () => {
        const result = await templateBuilderApi.publish(buildId);
        setPublished(`Published. Users can now use ${result.template_name} v${result.version}.`);
        return null;
      }),
    approve: () =>
      run(async () => {
        if (templateId === null) throw new Error('Save the template first.');
        const result = await templateBuilderApi.approve(templateId);
        return `Approved: v${result.version} is now ${result.status.replace(/_/g, ' ')}.`;
      }),
  };
}
