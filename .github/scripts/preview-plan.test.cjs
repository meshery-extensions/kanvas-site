const assert = require('node:assert/strict');
const test = require('node:test');
const { BUILD, ARTIFACT, destination, eligibleRun, matchingPR, matchingArtifact } = require('./preview-plan.cjs');

const repository = { id: 10 };
const workflow = { id: 101, path: BUILD };
const head = 'a'.repeat(40);
const run = { id: 110, run_attempt: 2, workflow_id: workflow.id, path: BUILD, repository, event: 'pull_request',
  status: 'completed', conclusion: 'success', head_sha: head, head_branch: 'docs',
  head_repository: { id: 11, owner: { login: 'contributor' } }, pull_requests: [] };
const pr = { number: 3, state: 'open', base: { ref: 'master', repo: repository },
  head: { ref: 'docs', sha: head, repo: run.head_repository } };
const artifact = { id: 120, name: `${ARTIFACT}${run.run_attempt}`, expired: false, size_in_bytes: 100, digest: `sha256:${'b'.repeat(64)}`,
  workflow_run: { id: run.id, repository_id: repository.id, head_repository_id: 11, head_sha: head, head_branch: 'docs' } };

test('accepts a verified fork build and binds its artifact to the live PR', () => {
  assert.ok(eligibleRun(run, workflow, repository));
  assert.ok(matchingPR(pr, run, repository));
  assert.equal(matchingArtifact([artifact], run, repository), artifact);
});

test('skips a wrong workflow, event, repository, or build state', () => {
  for (const change of [{ workflow_id: 2 }, { event: 'push' }, { repository: { id: 2 } },
      { path: 'other.yml' }, { status: 'queued' }, { conclusion: 'failure' }]) {
    assert.equal(eligibleRun({ ...run, ...change }, workflow, repository), false);
  }
});

test('skips stale, closed, retargeted and other-fork pull requests', () => {
  for (const change of [{ state: 'closed' }, { base: { ...pr.base, ref: 'other' } },
      { head: { ...pr.head, sha: 'b'.repeat(40) } }, { head: { ...pr.head, repo: { id: 12 } } }]) {
    assert.equal(matchingPR({ ...pr, ...change }, run, repository), false);
  }
});

test('requires one non-expired registered artifact with the exact repository and head', () => {
  assert.equal(matchingArtifact([artifact, artifact], run, repository), null);
  for (const change of [{ expired: true }, { digest: '' }, { name: 'old' },
      { workflow_run: { ...artifact.workflow_run, id: 42 } },
      { workflow_run: { ...artifact.workflow_run, head_sha: 'b'.repeat(40) } },
      { workflow_run: { ...artifact.workflow_run, head_repository_id: 42 } }]) {
    assert.equal(matchingArtifact([{ ...artifact, ...change }], run, repository), null);
  }
});

test('requires separately hosted Pages with HTTPS and the expected deployment branch', () => {
  const owner = 'example/production';
  const repo = 'example/previews';
  const origin = 'https://previews.example.net';
  const pages = { html_url: origin, https_enforced: true, source: { branch: 'gh-pages', path: '/' } };
  assert.deepEqual(destination(repo, origin, owner, pages), { repo, origin });
  assert.throws(() => destination(owner, origin, owner, pages));
  assert.throws(() => destination(repo, 'https://previews.kanvas.new', owner, pages));
  assert.throws(() => destination(repo, `${origin}/subproject`, owner, pages));
  assert.throws(() => destination(repo, origin, owner, { ...pages, https_enforced: false }));
  assert.throws(() => destination(repo, origin, owner, { ...pages, source: { branch: 'master', path: '/' } }));
});
