const assert = require("assert")
const Model = require("../Model.js")

const nodes = [
  { name: "AUTO", label: "Auto", section: "auto", delay: 40 },
  { name: "nl", label: "🇳🇱 Нидерланды", section: "countries", delay: 20 },
  { name: "de", label: "🇩🇪 Германия", section: "countries", delay: 50 },
  { name: "w", label: "🇩🇪 Белый список 7a", section: "whitelist", delay: 0 },
  { name: "s", label: "🚀 Авто выбор", section: "service", delay: 0 },
]

assert.deepStrictEqual(Model.sortNodes(nodes).map(n => n.name), ["AUTO", "de", "nl", "w", "s"])
assert.deepStrictEqual(Model.filterNodes(nodes, "герм").map(n => n.name), ["de"])
assert.strictEqual(Model.formatDelay(0), "—")
assert.strictEqual(Model.formatDelay(42), "42 ms")
assert.strictEqual(Model.usedTraffic({ upload: 5, download: 7 }), 12)
assert.strictEqual(Model.sectionLabel("countries", (key, english) => english), "Countries")
console.log("model tests passed")
