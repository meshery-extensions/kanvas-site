// A workflow_run's pull_requests list can be empty for a fork. Resolve the live
// PR through GitHub, never from a file inside the preview artifact.
const BUILD = '.github/workflows/build-site-preview.yml';
const ARTIFACT = 'kanvas-preview-v2-';
const sha = /^[a-f0-9]{40}$/;
const digest = /^sha256:[a-f0-9]{64}$/;

function destination(repo, origin, source, pages) {
  if (!/^[A-Za-z0-9-]+\/[A-Za-z0-9_.-]+$/.test(repo) || repo.toLowerCase() === source.toLowerCase()) {
    throw new Error('The preview destination must be a separate repository.');
  }
  if (!/^https:\/\/[a-z0-9][a-z0-9.-]*\.[a-z]{2,}$/.test(origin)) {
    throw new Error('Configure the HTTPS origin of a dedicated Pages site, without a path.');
  }
  const host = new URL(origin).hostname;
  if (host === 'kanvas.new' || host.endsWith('.kanvas.new')) {
    throw new Error('A Kanvas production domain cannot host PR previews.');
  }
  const url = new URL(pages.html_url);
  if (url.hostname !== host || url.pathname !== '/' || url.port || url.search || url.hash ||
      !pages.https_enforced || pages.source?.branch !== 'gh-pages' || pages.source?.path !== '/') {
    throw new Error('The dedicated preview origin does not match the HTTPS Pages configuration.');
  }
  return { repo, origin };
}

function eligibleRun(run, workflow, repository) {
  return workflow.path === BUILD && run.workflow_id === workflow.id && run.path === BUILD &&
    run.repository?.id === repository.id && run.event === 'pull_request' && run.status === 'completed' &&
    run.conclusion === 'success' && Number.isSafeInteger(run.id) && Number.isSafeInteger(run.run_attempt) && run.run_attempt > 0 && sha.test(run.head_sha) &&
    Number.isSafeInteger(run.head_repository?.id) && !!run.head_repository?.owner?.login && !!run.head_branch;
}

function matchingPR(pr, run, repository) {
  return Number.isSafeInteger(pr.number) && pr.number > 0 && pr.state === 'open' &&
    pr.base?.repo?.id === repository.id && pr.base?.ref === 'master' &&
    pr.head?.repo?.id === run.head_repository.id && pr.head?.ref === run.head_branch &&
    pr.head?.sha === run.head_sha;
}

function matchingArtifact(list, run, repository) {
  const items = list.filter((artifact) => artifact.name === `${ARTIFACT}${run.run_attempt}`);
  if (items.length !== 1) return null;
  const artifact = items[0];
  const owner = artifact.workflow_run;
  if (artifact.expired !== false || !Number.isSafeInteger(artifact.id) || !digest.test(artifact.digest) ||
      !Number.isSafeInteger(artifact.size_in_bytes) || artifact.size_in_bytes <= 0 || artifact.size_in_bytes > 80 * 1024 * 1024 ||
      owner?.id !== run.id || owner.repository_id !== repository.id || owner.head_repository_id !== run.head_repository.id ||
      owner.head_sha !== run.head_sha || owner.head_branch !== run.head_branch) return null;
  return artifact;
}

async function previewAbsent(getContent, { owner, repo, ref, number }) {
  try {
    await getContent({ owner, repo, ref, path: `pr-preview/pr-${number}` });
    return false;
  } catch (error) {
    if (error.status === 404) return true;
    throw error;
  }
}

module.exports = { previewAbsent, BUILD, ARTIFACT, destination, eligibleRun, matchingPR, matchingArtifact };
