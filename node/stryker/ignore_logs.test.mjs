//     node --test node/stryker/ignore_logs.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";

import { isLogCall, strykerPlugins } from "./ignore_logs.mjs";

const name = (value) => ({ type: "Identifier", name: value });
const call = (callee) => ({ type: "CallExpression", callee });
const method = (receiver, property) => call({ type: "MemberExpression", object: name(receiver), property: name(property) });
const receivers = new Set(["console"]);

test("a log call below error level is ignored", () => {
  for (const node of [call(name("log")), method("console", "warn"), method("console", "log")]) {
    assert.equal(isLogCall(node, receivers), true);
  }
});

test("an error, and a receiver that is no logger, are mutated", () => {
  for (const node of [method("console", "error"), method("toast", "info"), method("Math", "log"), call(name("report"))]) {
    assert.equal(isLogCall(node, receivers), false);
  }
});

// StrykerJS removes a call written as a statement from the statement's node, before the call itself is visited
test("a log call written as a statement is ignored with its statement, an error's is not", () => {
  const statement = (expression) => ({ type: "ExpressionStatement", expression });
  assert.equal(isLogCall(statement(method("console", "warn")), receivers), true);
  assert.equal(isLogCall(statement(method("console", "error")), receivers), false);
  assert.equal(isLogCall(statement(name("log")), receivers), false);
});

test("the plugin ignores what the config's receivers log, and no other receiver's", () => {
  const [{ kind, name: pluginName, factory }] = strykerPlugins;
  assert.deepEqual([kind, pluginName, factory.inject], ["Ignore", "noise", ["options"]]);
  const ignorer = factory({ noiseLogReceivers: ["logger"] });
  assert.equal(ignorer.shouldIgnore({ node: method("logger", "debug") }), "log call below error level");
  assert.equal(ignorer.shouldIgnore({ node: method("console", "debug") }), undefined);
});
