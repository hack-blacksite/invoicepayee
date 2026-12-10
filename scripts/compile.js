#!/usr/bin/env node
// Compile contracts/InvoicePayee.sol with solc-js, Shanghai EVM (Aevum's
// EVM version per the official starter-kit docs; Cancun opcodes revert).
// Usage:  npm install solc@0.8.26 && node scripts/compile.js
// Writes build/InvoicePayee.json {abi, bytecode, compiler, evmVersion}.
const fs = require("fs");
const path = require("path");
const solc = require("solc");

const root = path.join(__dirname, "..");
const source = fs.readFileSync(path.join(root, "contracts/InvoicePayee.sol"), "utf8");
const input = {
  language: "Solidity",
  sources: { "InvoicePayee.sol": { content: source } },
  settings: {
    evmVersion: "shanghai",
    optimizer: { enabled: true, runs: 200 },
    outputSelection: { "*": { "*": ["abi", "evm.bytecode.object"] } },
  },
};
const out = JSON.parse(solc.compile(JSON.stringify(input)));
const errors = (out.errors || []).filter((e) => e.severity === "error");
if (errors.length) {
  console.error(errors.map((e) => e.formattedMessage).join("\n"));
  process.exit(1);
}
const c = out.contracts["InvoicePayee.sol"]["InvoicePayee"];
const artifact = {
  contract: "InvoicePayee",
  compiler: solc.version(),
  evmVersion: "shanghai",
  optimizer: { enabled: true, runs: 200 },
  abi: c.abi,
  bytecode: "0x" + c.evm.bytecode.object,
};
fs.mkdirSync(path.join(root, "build"), { recursive: true });
fs.writeFileSync(path.join(root, "build/InvoicePayee.json"), JSON.stringify(artifact, null, 2) + "\n");
console.log(`compiled InvoicePayee: ${artifact.bytecode.length / 2 - 1} bytes bytecode, solc ${artifact.compiler}, evm shanghai`);
