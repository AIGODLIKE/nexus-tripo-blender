// SPDX-FileCopyrightText: 2026 ACGGIT
// SPDX-FileCopyrightText: 2026 sunkanwei
// SPDX-License-Identifier: GPL-3.0-only
// Offline check of the workbench's paid-submit boundary during asynchronous drops.
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

test("only the latest successful drop can replace the image used for generation", async () => {
  const nodes = new Map();
  const node = () => ({
    dataset: {},
    append() {},
    prepend() {},
    replaceChildren() {},
    setAttribute() {},
    addEventListener() {},
    contains(hit) { return hit === this; },
  });
  const document = {
    createElement: node,
    getElementById(id) {
      if (!nodes.has(id)) nodes.set(id, node());
      return nodes.get(id);
    },
    elementFromPoint(x) { return x > 0 ? nodes.get("source") : null; },
  };
  const reads = new Map();
  const receipts = new Map();
  const submissions = [];
  const ui = {
    action: {
      async call(actionName, data) {
        assert.equal(actionName, "plugin.nexus_tripo.studio");
        if (data.cmd === "init") return new Promise(() => {});
        if (data.cmd === "submit") submissions.push(data.sources.main);
        return { ok: true, data: 30 };
      },
      async callWithResource(actionName, { resource }) {
        assert.equal(actionName, "plugin.nexus_tripo.drop_image");
        return { ok: true, data: { id: resource, status: "ready", kind: "image" } };
      },
    },
    resource: {
      arrayBuffer(id) {
        return new Promise((resolve, reject) => reads.set(id, { resolve, reject }));
      },
      async reportImport([record]) { receipts.set(record.importId, record); },
    },
  };
  const page = vm.createContext({
    document,
    window: { acquireNexusWebUI: () => ui, addEventListener() {} },
    icon: node,
    crypto,
    innerWidth: 1000,
  });
  const run = (code) => vm.runInContext(code, page);
  run(readFileSync(path.join(__dirname, "../web/app.js"), "utf8"));
  run(`ops.image3d = {group: "模型", source: "image", fields: []};
       sources.main = "old";
       records = [{id: "old", kind: "image", status: "ready"}];
       current = {online: true, keyed: true};
       formValues = () => ({});
       renderForm = () => refreshQuote();
       sync = async () => {};
       $("right").hidden = $("left").hidden = true;`);
  const drop = (id, x = 1) => page.receiveImageDrop({
    importId: id,
    source: "drop",
    clientPoint: { x, y: 1 },
    files: [{ itemId: id, resourceRef: id, mime: "image/png" }],
  });

  const older = drop("A"), newer = drop("B");
  await page.refreshQuote();
  assert.equal(nodes.get("submit").disabled, true);
  await page.submitOperation("image3d");
  assert.deepEqual(submissions, []);
  reads.get("B").resolve("B");
  await newer;
  reads.get("A").reject(Error("旧图片读取失败"));
  await older;
  assert.equal(run("sources.main"), "B");
  assert.notEqual(nodes.get("notice").textContent, "旧图片读取失败");
  assert.equal(receipts.get("A").receipt, "failed");
  assert.equal(receipts.get("B").receipt, "released");

  const failed = drop("C");
  reads.get("C").reject(Error("图片损坏"));
  await failed;
  await drop("outside", -1);
  assert.equal(run("sources.main"), "B");
  assert.equal(receipts.get("C").ok, false);
  assert.equal(reads.has("outside"), false);
  assert.equal(receipts.get("outside").receipt, "released");
  await page.refreshQuote();
  assert.equal(nodes.get("submit").disabled, false);
  await page.submitOperation("image3d");
  assert.deepEqual(submissions, ["B"]);
});

function createWorkbenchHarness() {
  const nodes = new Map();
  const makeNode = (tag = "div") => {
    const el = {
      tagName: String(tag).toUpperCase(),
      dataset: {},
      children: [],
      attributes: {},
      classList: {
        _set: new Set(),
        toggle(cls, on) {
          if (on === undefined) {
            if (this._set.has(cls)) this._set.delete(cls);
            else this._set.add(cls);
          } else if (on) this._set.add(cls);
          else this._set.delete(cls);
        },
      },
      firstElementChild: { classList: { toggle() {} } },
      lastElementChild: { textContent: "" },
      value: "",
      textContent: "",
      placeholder: "",
      required: false,
      validity: { badInput: false },
      append(...items) {
        for (const item of items) if (item && typeof item === "object") this.children.push(item);
      },
      prepend(item) {
        if (item && typeof item === "object") this.children.unshift(item);
      },
      replaceChildren(...items) {
        this.children = items.filter((item) => item && typeof item === "object");
      },
      setAttribute(k, v) {
        this.attributes[k] = v;
      },
      addEventListener() {},
      querySelector() {
        return null;
      },
      contains(hit) {
        if (hit === this) return true;
        return this.children.some((child) => child.contains?.(hit));
      },
    };
    return el;
  };
  let hitNode = null;
  const document = {
    activeElement: null,
    addEventListener() {},
    createElement: makeNode,
    getElementById(id) {
      if (!nodes.has(id)) nodes.set(id, makeNode("div"));
      return nodes.get(id);
    },
    elementFromPoint(x) {
      return x > 0 ? hitNode : null;
    },
  };
  const stateResolvers = [];
  let stateCalls = 0;
  const ui = {
    action: {
      async call(actionName, data) {
        assert.equal(actionName, "plugin.nexus_tripo.studio");
        if (data.cmd === "init") return new Promise(() => {});
        if (data.cmd === "state") {
          stateCalls += 1;
          return new Promise((resolve) => stateResolvers.push(resolve));
        }
        return { ok: true, data: 10 };
      },
      async callWithResource(actionName, { resource }) {
        assert.equal(actionName, "plugin.nexus_tripo.drop_image");
        return { ok: true, data: { id: resource, status: "ready", kind: "image", name: resource, slots: ["main"] } };
      },
    },
    resource: {
      async arrayBuffer(id) {
        return id;
      },
      async reportImport() {},
    },
  };
  const page = vm.createContext({
    document,
    window: { acquireNexusWebUI: () => ui, addEventListener() {} },
    icon: () => makeNode("svg"),
    crypto,
    innerWidth: 1000,
    innerHeight: 800,
    setTimeout,
    clearTimeout,
  });
  vm.runInContext(readFileSync(path.join(__dirname, "../web/model-settings.js"), "utf8"), page);
  vm.runInContext(readFileSync(path.join(__dirname, "../web/app.js"), "utf8"), page);
  return {
    page,
    nodes,
    document,
    setHit(node) {
      hitNode = node;
    },
    getStateCalls: () => stateCalls,
    resolveNextState(data) {
      const resolve = stateResolvers.shift();
      assert.ok(resolve, "Expected an in-flight state call");
      resolve({ ok: true, data });
    },
  };
}

test("draw <-> edit migrates prompt/settings, warns on incompatible options, preserves _imageExtra, and accepts dropped images", async () => {
  const { page, nodes, setHit } = createWorkbenchHarness();
  const run = (src) => vm.runInContext(src, page);
  run(`
    ops.draw = {
      group: "图片",
      source: "none",
      fields: [
        { key: "prompt", label: "描述", kind: "text", default: "" },
        { key: "model", label: "生成模型", kind: "select", default: "seedream_v5", options: { seedream_v5: "Seedream 5", seedream_v4: "Seedream 4", banana2: "Nano Banana 2" } },
        { key: "ratio", label: "图片比例", kind: "select", default: "1:1", options: { "1:1": "1:1", "16:9": "16:9" } },
        { key: "four_k", label: "4K 分辨率", kind: "bool", default: false },
        { key: "output_format", label: "首选图片格式", kind: "select", default: "png", options: { png: "PNG", jpeg: "JPEG" } },
        { key: "template", label: "创作模板", kind: "select", default: "", options: { "": "自由创作", asset_extraction: "提取主体", t_pose: "T 姿势" } },
      ],
    };
    ops.edit = {
      group: "图片",
      source: "image",
      fields: [
        { key: "prompt", label: "描述", kind: "text", default: "" },
        { key: "model", label: "生成模型", kind: "select", default: "seedream_v5", options: { seedream_v5: "Seedream 5", banana2: "Nano Banana 2" } },
        { key: "ratio", label: "图片比例", kind: "select", default: "1:1", options: { "1:1": "1:1", "16:9": "16:9" } },
        { key: "four_k", label: "4K 分辨率", kind: "bool", default: false },
        { key: "output_format", label: "首选图片格式", kind: "select", default: "png", options: { png: "PNG", jpeg: "JPEG" } },
        { key: "template", label: "创作模板", kind: "select", default: "", options: { "": "自由创作", "3d_enhance": "3D 增强", t_pose: "T 姿势" } },
      ],
    };
    code = "draw";
    values.draw = {
      prompt: "ceramic fox",
      model: "seedream_v4",
      ratio: "16:9",
      four_k: true,
      output_format: "jpeg",
      template: "asset_extraction",
      _imageExtra: true,
    };
    values.edit = { model: "banana2" };
    renderForm = () => {};
    renderNav = () => {};
    cards = () => {};
  `);

  const composer = nodes.get("composer") || page.document.getElementById("composer");
  setHit(composer);
  await page.receiveImageDrop({
    importId: "drop-edit-1",
    source: "drop",
    clientPoint: { x: 10, y: 10 },
    files: [{ itemId: "img1", resourceRef: "img1", mime: "image/png", name: "ref.png" }],
  });

  assert.equal(run("code"), "edit");
  assert.equal(run("sources.main"), "img1");
  assert.equal(run("values.edit.prompt"), "ceramic fox");
  assert.equal(run("values.edit.ratio"), "16:9");
  assert.equal(run("values.edit.output_format"), "jpeg");
  assert.equal(run("values.edit._imageExtra"), true);
  assert.equal(run("values.edit.model"), "seedream_v5");
  assert.equal(run("values.edit.template"), "");
  assert.equal(run("values.edit.four_k"), false);
  assert.match(nodes.get("notice").textContent, /Seedream 5/);
  assert.match(nodes.get("notice").textContent, /自由创作/);

  // Removing reference image migrates edited settings back to draw, keeping _imageExtra.
  run(`
    values.edit.prompt = "updated ceramic fox";
    values.edit._imageExtra = true;
    switchOp("draw", {});
  `);
  assert.equal(run("code"), "draw");
  assert.equal(run("values.draw.prompt"), "updated ceramic fox");
  assert.equal(run("values.draw._imageExtra"), true);
});

test("overlapping sync() runs follow-up poll and applyState preserves active input in properties", async () => {
  const { page, document, getStateCalls, resolveNextState } = createWorkbenchHarness();
  const run = (src) => vm.runInContext(src, page);
  run(`
    ops.image3d = { group: "模型", source: "image", fields: [] };
    code = "image3d";
    tab = "props";
    selected = "a1";
    records = [{ id: "a1", name: "Cube", kind: "model", status: "ready", slots: ["main"] }];
    let propRenders = 0;
    properties = () => { propRenders += 1; };
    cards = () => {};
    renderForm = () => {};
    renderSource = () => {};
    refreshQuote = () => {};
  `);

  const first = page.sync();
  const second = page.sync();
  assert.equal(getStateCalls(), 1);
  resolveNextState({
    assets: [{ id: "a1", name: "Cube", kind: "model", status: "ready", slots: ["main"] }],
    assetCount: 1,
    assetVersion: 1,
    scene: "",
    keyed: true,
    online: true,
    balance: 100,
    connectionError: "",
    picker: {},
    dragNotice: [0, ""],
  });
  await new Promise((r) => setImmediate(r));
  assert.equal(getStateCalls(), 2);

  // Simulate user actively typing inside a #properties input during the follow-up state update.
  const propsPanel = document.getElementById("properties");
  const input = document.createElement("input");
  propsPanel.append(input);
  document.activeElement = input;

  resolveNextState({
    assets: [{ id: "a1", name: "Cube", kind: "model", status: "running", progress: 50, slots: ["main"] }],
    assetCount: 1,
    assetVersion: 2,
    scene: "",
    keyed: true,
    online: true,
    balance: 100,
    connectionError: "",
    picker: {},
    dragNotice: [0, ""],
  });
  await Promise.all([first, second]);
  assert.equal(run("latest"), 2);
  assert.equal(run("propRenders"), 0);
});

test("retopo clamps face_limit across quad/model switches and faceControl disallows blank auto placeholder", () => {
  const { page } = createWorkbenchHarness();
  const run = (src) => vm.runInContext(src, page);
  run(`
    activeModel = "v3.1";
    ops.retopo = {
      group: "重拓扑",
      source: "model",
      fields: [
        { key: "model", label: "重拓扑算法", kind: "select", default: "v3.0", options: { "v3.0": "v3", "v1.0": "v1" } },
        { key: "quad", label: "四边面网格", kind: "bool", default: false },
        { key: "face_limit", label: "目标面数", kind: "int", default: 5000, min: 1, max: 2000000 },
      ],
    };
    code = "retopo";
    values.retopo = { model: "v3.0", quad: false, face_limit: 18000 };
    values.retopo.quad = true;
    clampRetopoFaceLimit();
  `);
  assert.equal(run("values.retopo.face_limit"), 10000);

  run(`
    values.retopo = { model: "v1.0", quad: false, face_limit: 500000 };
    values.retopo.model = "v3.0";
    clampRetopoFaceLimit();
  `);
  assert.equal(run("values.retopo.face_limit"), 20000);

  run(`
    values.retopo = { model: "v1.0", quad: false, face_limit: 10 };
    values.retopo.model = "v3.0";
    clampRetopoFaceLimit();
  `);
  assert.equal(run("values.retopo.face_limit"), 500);

  const changes = [];
  const block = page.faceControl(
    { model: "v3.0", quad: true, face_limit: 5000 },
    (val) => changes.push(val),
    [500, 10000],
    { optional: false },
  );
  const numInput = block.children[1];
  assert.notEqual(numInput.placeholder, "自动");
  assert.equal(numInput.required, true);
  numInput.value = "";
  numInput.oninput();
  assert.deepEqual(changes, []);
  numInput.onchange();
  assert.equal(String(numInput.value), "5000");
  assert.deepEqual(changes, [5000]);
});
