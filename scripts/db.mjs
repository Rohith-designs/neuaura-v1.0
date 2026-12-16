import { spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import path from 'node:path';
import process from 'node:process';

const rootDir = process.cwd();
const action = process.argv[2] || 'init';
const isWin = process.platform === 'win32';
const backendDir = path.join(rootDir, 'backend');
const pylibsDir = path.join(backendDir, '.pylibs');
const windowsVenvPython = path.join(backendDir, '.venv', 'Scripts', 'python.exe');
const unixVenvPython = path.join(backendDir, '.venv', 'bin', 'python');
const venvPython = isWin ? windowsVenvPython : unixVenvPython;
const pythonBin = existsSync(venvPython)
  ? venvPython
  : (isWin ? 'python' : 'python3');
const existingPythonPath = process.env.PYTHONPATH ? `${path.delimiter}${process.env.PYTHONPATH}` : '';
const pythonPath = existsSync(pylibsDir)
  ? `${backendDir}${path.delimiter}${pylibsDir}${existingPythonPath}`
  : `${backendDir}${existingPythonPath}`;

const commandMap = {
  init: ['-m', 'app.database.cli', 'init'],
  seed: ['-m', 'app.database.cli', 'seed'],
  migrate: ['-m', 'alembic', 'upgrade', 'head'],
};

const cmdArgs = commandMap[action];
if (!cmdArgs) {
  console.error(`Unknown action: ${action}. Use init | seed | migrate`);
  process.exit(1);
}

const result = spawnSync(pythonBin, cmdArgs, {
  cwd: backendDir,
  stdio: 'inherit',
  env: { ...process.env, PYTHONPATH: pythonPath },
});
process.exit(result.status ?? 1);
