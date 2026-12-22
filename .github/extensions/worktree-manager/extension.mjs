import { execFile } from "node:child_process";
import { createHash } from "node:crypto";
import { access, realpath } from "node:fs/promises";
import { dirname, join, parse } from "node:path";
import { promisify } from "node:util";
import {
    defineWorkflow,
    joinSession,
} from "@microsoft/copilot-sdk/extension";

const execFileAsync = promisify(execFile);
const operations = new Set([
    "list",
    "create",
    "open",
    "complete",
    "archive",
    "remove",
    "prune",
]);
const commandAuthorizations = new Map();
const commandResults = new Map();

function failure(message) {
    return {
        textResultForLlm: JSON.stringify({
            error: { code: "worktree_extension_failure", message },
        }),
        resultType: "failure",
    };
}

async function isFile(path) {
    try {
        await access(path);
        return true;
    } catch {
        return false;
    }
}

async function findRepositoryRoot() {
    let current = await realpath(process.cwd());
    while (true) {
        if (
            (await isFile(join(current, "tools", "workshop_puppets.py"))) &&
            (await isFile(join(current, "src", "workshop_puppets", "cli.py")))
        ) {
            return current;
        }
        const parent = dirname(current);
        if (parent === current || current === parse(current).root) return null;
        current = parent;
    }
}

function launcherCandidates(root) {
    const launcher = join(root, "tools", "workshop_puppets.py");
    const isolated = ["-I", "-S", launcher, "worktree"];
    const candidates = [];
    if (process.env.WORKSHOP_PUPPETS_PYTHON) {
        candidates.push({
            file: process.env.WORKSHOP_PUPPETS_PYTHON,
            prefix: isolated,
        });
    }
    return candidates.concat([
        {
            file: "uv",
            prefix: ["run", "--no-sync", "python", ...isolated],
        },
        { file: "python3.12", prefix: isolated },
        { file: "py", prefix: ["-3.12", ...isolated] },
    ]);
}

function validateToolArguments(args) {
    if (!args || typeof args.token !== "string" || !args.token) {
        return "token must be a non-empty string";
    }
    if (!args || !Array.isArray(args.arguments)) {
        return "arguments must be an array of strings";
    }
    if (!args.arguments.every((value) => typeof value === "string")) {
        return "arguments must be an array of strings";
    }
    if (!operations.has(args.arguments[0])) {
        return "the only allowed command is the worktree command group";
    }
    if (args.arguments.some((value) => value.includes("\0"))) {
        return "arguments cannot contain NUL bytes";
    }
    if (
        commandAuthorizations.get(args.token) !==
        JSON.stringify(args.arguments)
    ) {
        return "the worktree command is not authorized for this workflow step";
    }
    return null;
}

async function executeWorktreeCommand(args) {
    const root = await findRepositoryRoot();
    if (!root) {
        return failure("the active session is not inside the workshop repository");
    }
    const cliArguments = args.arguments.slice();
    for (const candidate of launcherCandidates(root)) {
        try {
            const { stdout } = await execFileAsync(
                candidate.file,
                [...candidate.prefix, ...cliArguments],
                {
                    cwd: root,
                    shell: false,
                    windowsHide: true,
                    timeout: 120_000,
                    maxBuffer: 4 * 1024 * 1024,
                    env: {
                        ...process.env,
                        GIT_TERMINAL_PROMPT: "0",
                        GH_PROMPT_DISABLED: "1",
                        GIT_PAGER: "cat",
                        GH_PAGER: "cat",
                    },
                },
            );
            return {
                textResultForLlm: stdout,
                resultType: "success",
            };
        } catch (error) {
            if (error?.code === "ENOENT") continue;
            const message =
                error?.stderr?.trim() ||
                error?.stdout?.trim() ||
                error?.message ||
                "launcher failed";
            return failure(message);
        }
    }
    return failure("Python 3.12 or uv is unavailable");
}

async function runWorktreeCommand(args) {
    const invalid = validateToolArguments(args);
    if (invalid) return failure(invalid);
    commandAuthorizations.delete(args.token);
    let result;
    try {
        result = await executeWorktreeCommand(args);
    } catch (error) {
        result = failure(error?.message || "worktree launcher failed");
    }
    commandResults.set(args.token, result);
    return result;
}

function text(value, field) {
    if (typeof value !== "string" || value.length === 0 || value.includes("\0")) {
        throw new Error(`${field} must be a non-empty string`);
    }
    return value;
}

function boolean(value, field) {
    if (typeof value !== "boolean") {
        throw new Error(`${field} must be a boolean`);
    }
    return value;
}

function optionalText(args, field, cliArguments, option) {
    if (args[field] === undefined) return;
    cliArguments.push(option, text(args[field], field));
}

function optionalFlag(args, field, cliArguments, option) {
    if (args[field] === undefined) return;
    if (boolean(args[field], field)) cliArguments.push(option);
}

function buildCliArguments(args, apply, expectedPlanSha256) {
    if (!args || typeof args !== "object" || Array.isArray(args)) {
        throw new Error("workflow arguments must be an object");
    }
    const operation = text(args.operation, "operation");
    if (!operations.has(operation)) {
        throw new Error(`unsupported worktree operation: ${operation}`);
    }
    if (args.apply !== undefined) boolean(args.apply, "apply");
    if (apply && (operation === "list" || operation === "complete")) {
        throw new Error(`${operation} is read-only and does not accept apply`);
    }

    const cliArguments = [operation];
    if (operation === "create") {
        cliArguments.push(text(args.name, "name"));
        cliArguments.push("--branch", text(args.branch, "branch"));
        optionalText(args, "base", cliArguments, "--base");
        optionalText(args, "remote", cliArguments, "--remote");
        optionalFlag(args, "updateBase", cliArguments, "--update-base");
    } else if (operation === "open") {
        cliArguments.push(text(args.worktree, "worktree"));
    } else if (operation === "complete") {
        cliArguments.push(text(args.worktree, "worktree"));
        optionalText(args, "archiveTag", cliArguments, "--archive-tag");
        optionalText(args, "remote", cliArguments, "--remote");
    } else if (operation === "archive") {
        cliArguments.push(text(args.worktree, "worktree"));
        cliArguments.push(
            "--archive-tag",
            text(args.archiveTag, "archiveTag"),
        );
        optionalText(args, "remote", cliArguments, "--remote");
        optionalFlag(args, "pushTag", cliArguments, "--push-tag");
    } else if (operation === "remove") {
        cliArguments.push(text(args.worktree, "worktree"));
        optionalText(args, "archiveTag", cliArguments, "--archive-tag");
        optionalText(args, "remote", cliArguments, "--remote");
        optionalFlag(args, "deleteBranch", cliArguments, "--delete-branch");
        optionalFlag(args, "allowDirty", cliArguments, "--allow-dirty");
        optionalFlag(args, "allowUnmerged", cliArguments, "--allow-unmerged");
        optionalFlag(args, "allowUnarchived", cliArguments, "--allow-unarchived");
    } else if (operation === "prune") {
        optionalFlag(
            args,
            "removeEmptyOrphans",
            cliArguments,
            "--remove-empty-orphans",
        );
    }
    optionalText(args, "worktreesRoot", cliArguments, "--worktrees-root");
    if (apply) {
        if (
            typeof expectedPlanSha256 !== "string" ||
            !/^[0-9a-f]{64}$/.test(expectedPlanSha256)
        ) {
            throw new Error("apply requires the reviewed plan SHA-256");
        }
        cliArguments.push(
            "--apply",
            "--expected-plan-sha256",
            expectedPlanSha256,
        );
    }
    return cliArguments;
}

function parseRunnerResult(value, phase) {
    if (!value || typeof value.json !== "string") {
        throw new Error(`${phase} subagent did not return the launcher result`);
    }
    let parsed;
    try {
        parsed = JSON.parse(value.json);
    } catch (error) {
        throw new Error(`${phase} launcher output was not valid JSON: ${error.message}`);
    }
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        throw new Error(`${phase} launcher output was not a JSON object`);
    }
    return parsed;
}

function planOutputSha256(output) {
    const normalized = output.replaceAll("\r\n", "\n").replaceAll("\r", "\n");
    return createHash("sha256").update(normalized, "utf8").digest("hex");
}

function agentPrompt(token, argumentsValue) {
    return [
        "You are the bounded worktree launcher for this workflow.",
        "Call the extension tool worktree_manager_cli exactly once with this exact",
        "JSON argument object, changing nothing:",
        JSON.stringify({ token, arguments: argumentsValue }),
        "Do not call any other tool, do not edit files, and do not run a shell command.",
        "Return only JSON in the form {\"json\":\"<exact stdout from the tool>\"}.",
        "If the tool fails, preserve its exact JSON error string in json and return it.",
    ].join("\n");
}

async function runAuthorizedAgent(ctx, phase, argumentsValue) {
    const token = `${ctx.runId}:${phase}`;
    return ctx.step(`authorized-worktree-agent-v2:${phase}`, async () => {
        commandAuthorizations.set(token, JSON.stringify(argumentsValue));
        try {
            await ctx.agent(agentPrompt(token, argumentsValue), {
                label: `worktrees:${ctx.args.operation}:${phase}`,
                schema: runnerOutputSchema,
            });
            const result = commandResults.get(token);
            if (commandAuthorizations.has(token) || !result) {
                throw new Error(
                    `${phase} subagent did not invoke the authorized launcher tool`,
                );
            }
            return { json: result.textResultForLlm };
        } finally {
            commandAuthorizations.delete(token);
            commandResults.delete(token);
        }
    });
}

const runnerOutputSchema = {
    type: "object",
    required: ["json"],
    properties: {
        json: { type: "string" },
    },
    additionalProperties: false,
};

const manageWorktrees = defineWorkflow({
    meta: {
        name: "manage-worktrees",
        description:
            "Plan and explicitly resume apply for safe local Git worktree " +
            "list/create/open/complete/archive/remove/prune operations.",
        phases: [
            { title: "Plan", detail: "Run the read-only repository launcher." },
            {
                title: "Apply approval",
                detail: "Pause at a durable checkpoint before any mutation.",
            },
            { title: "Apply", detail: "Resume the exact approved operation." },
        ],
        argsSchema: {
            type: "object",
            required: ["operation"],
            properties: {
                operation: {
                    type: "string",
                    enum: [
                        "list",
                        "create",
                        "open",
                        "complete",
                        "archive",
                        "remove",
                        "prune",
                    ],
                },
                name: { type: "string" },
                branch: { type: "string" },
                base: { type: "string" },
                remote: { type: "string" },
                worktree: { type: "string" },
                archiveTag: { type: "string" },
                worktreesRoot: { type: "string" },
                updateBase: { type: "boolean" },
                pushTag: { type: "boolean" },
                deleteBranch: { type: "boolean" },
                allowDirty: { type: "boolean" },
                allowUnmerged: { type: "boolean" },
                allowUnarchived: { type: "boolean" },
                removeEmptyOrphans: { type: "boolean" },
                apply: { type: "boolean" },
            },
        },
        limits: {
            maxConcurrentSubagents: 1,
            maxTotalSubagents: 2,
        },
    },
    run: async (ctx) => {
        const planArguments = buildCliArguments(ctx.args, false);
        const apply = argsApply(ctx.args);
        ctx.phase("Plan");
        const planOutput = await runAuthorizedAgent(ctx, "plan", planArguments);
        const plan = parseRunnerResult(planOutput, "plan");
        if (!apply) {
            return {
                status: plan.error ? "failed" : "planned",
                plan,
            };
        }
        if (ctx.args.operation === "list" || ctx.args.operation === "complete") {
            throw new Error(`${ctx.args.operation} is read-only`);
        }
        if (
            plan.status === "blocked" ||
            plan.status === "failed" ||
            plan.error
        ) {
            return { status: "blocked", plan };
        }

        ctx.phase("Apply approval");
        await ctx.pause(`apply:${ctx.args.operation}`);
        ctx.phase("Apply");
        const planSha256 = planOutputSha256(planOutput.json);
        const applyArguments = buildCliArguments(
            ctx.args,
            true,
            planSha256,
        );
        const applyOutput = await runAuthorizedAgent(
            ctx,
            "apply",
            applyArguments,
        );
        const result = parseRunnerResult(applyOutput, "apply");
        return {
            status: result.error ? "failed" : (result.status ?? "completed"),
            plan,
            result,
        };
    },
});

function argsApply(args) {
    if (args.apply === undefined) return false;
    return boolean(args.apply, "apply");
}

await joinSession({
    workflows: [manageWorktrees],
    tools: {
        definitions: [
            {
                name: "worktree_manager_cli",
                description:
                    "Run only the repository's isolated worktree launcher " +
                    "with an argument array. Mutations require --apply.",
                parameters: {
                    type: "object",
                    required: ["token", "arguments"],
                    properties: {
                        token: {
                            type: "string",
                            description:
                                "One-use authorization token for the current " +
                                "workflow step.",
                        },
                        arguments: {
                            type: "array",
                            items: { type: "string" },
                            description:
                                "Arguments beginning with a supported worktree " +
                                "operation; no shell command is accepted.",
                        },
                    },
                },
                handler: runWorktreeCommand,
            },
        ],
    },
});
