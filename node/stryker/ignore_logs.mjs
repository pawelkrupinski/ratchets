// StrykerJS ignorer "noise": a log call below ERROR is not mutated (such logs are neither mutated nor tested; ERROR texts stay
// mutated and asserted). Nothing else is ignored. A log is a bare `log(...)`, or a below-error method of a receiver the run's
// config names in `noiseLogReceivers`: another receiver's `.info(...)` may be something a user sees.
//
// It imports nothing: a plugin is the plain object `declareFactoryPlugin` returns, so a vendored copy loads wherever it lies.

const LOG_METHODS = new Set(["log", "info", "debug", "warn", "trace"]);

const isLogExpression = (node, receivers) =>
  node.type === "CallExpression" &&
  ((node.callee.type === "Identifier" && node.callee.name === "log") ||
    (node.callee.type === "MemberExpression" && receivers.has(node.callee.object.name) && LOG_METHODS.has(node.callee.property.name)));

// The mutant that removes a whole statement is placed on the statement, so a statement that is a log call counts too.
export const isLogCall = (node, receivers) => isLogExpression(node.type === "ExpressionStatement" ? node.expression : node, receivers);

function noiseIgnorer(options) {
  const receivers = new Set(options.noiseLogReceivers);
  return { shouldIgnore: (path) => (isLogCall(path.node, receivers) ? "log call below error level" : undefined) };
}
noiseIgnorer.inject = ["options"];

export const strykerValidationSchema = {
  properties: { noiseLogReceivers: { type: "array", items: { type: "string" }, default: [] } },
};
export const strykerPlugins = [{ kind: "Ignore", name: "noise", factory: noiseIgnorer }];
