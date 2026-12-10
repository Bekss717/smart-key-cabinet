import test from "node:test";
import assert from "node:assert/strict";
import { signInWithCredentials } from "../src/services/auth.mjs";
const baseUrl = "http://localhost:8000";
const success = {
  access_token: "signed-token",
  token_type: "bearer",
  user: { id: 7, username: "alex", full_name: "Alex Morgan", role: "employee" },
};

test("only a successful backend response commits the authenticated session", async () => {
  let committed;
  await signInWithCredentials(
    " alex ",
    " password ",
    (session) => {
      committed = session;
    },
    {
      baseUrl,
      fetchImpl: async (url, options) => {
        assert.equal(url, `${baseUrl}/api/auth/login`);
        assert.deepEqual(JSON.parse(options.body), {
          username: "alex",
          password: " password ",
        });
        assert.equal(committed, undefined);
        return { ok: true, status: 200, json: async () => success };
      },
    },
  );
  assert.equal(committed.user.id, 7);
  assert.equal(committed.user.name, "Alex Morgan");
  assert.equal(committed.accessToken, "signed-token");
});

for (const status of [401, 422, 429, 500]) {
  test(`HTTP ${status} never commits a dashboard session`, async () => {
    let commits = 0;
    await assert.rejects(
      signInWithCredentials("alex", "wrong-password", () => commits++, {
        baseUrl,
        fetchImpl: async () => ({ ok: false, status }),
      }),
    );
    assert.equal(commits, 0);
  });
}
test("network errors never fall back to a mock user", async () => {
  let commits = 0;
  await assert.rejects(
    signInWithCredentials("alex", "demo1234", () => commits++, {
      baseUrl,
      fetchImpl: async () => {
        throw new TypeError("fetch failed");
      },
    }),
    /Cannot reach the server/,
  );
  assert.equal(commits, 0);
});
test("malformed success response cannot authenticate", async () => {
  await assert.rejects(
    signInWithCredentials(
      "alex",
      "password",
      () => assert.fail("must not commit"),
      {
        baseUrl,
        fetchImpl: async () => ({
          ok: true,
          status: 200,
          json: async () => ({ user: { username: "alex" } }),
        }),
      },
    ),
    /invalid login response/,
  );
});
test("timeout rejects without creating a session", async () => {
  await assert.rejects(
    signInWithCredentials(
      "alex",
      "password",
      () => assert.fail("must not commit"),
      {
        baseUrl,
        timeoutMs: 5,
        fetchImpl: (_url, { signal }) =>
          new Promise((_resolve, reject) => {
            signal.addEventListener("abort", () =>
              reject(
                Object.assign(new Error("timeout"), { name: "AbortError" }),
              ),
            );
          }),
      },
    ),
    /too long/,
  );
});
