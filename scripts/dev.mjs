import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import path from 'node:path';
import process from 'node:process';

const rootDir = process.cwd();
const args = process.argv.slice(2);
const backendOnly = args.includes('--backend-only');
const frontendOnly = args.includes('--frontend-only');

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

const children = [];

function startProcess(name, cmd, cmdArgs, cwd) {
  const child = spawn(cmd, cmdArgs, {
    cwd,
    stdio: 'inherit',
    shell: isWin && cmd.endsWith('.cmd'),
    env: {
      ...process.env,
      PYTHONUNBUFFERED: '1',
      PYTHONPATH: pythonPath,
    },
  });
  child.on('exit', (code) => {
    if (code !== null && code !== 0) {
      console.error(`[${name}] exited with code ${code}`);
    }
  });
  children.push(child);
  return child;
}

function shutdown() {
  for (const child of children) {
    if (!child.killed) {
      child.kill('SIGINT');
    }
  }
  process.exit(0);
}

process.on('SIGINT', shutdown);
process.on('SIGTERM', shutdown);

if (!frontendOnly) {
  console.log(`[NEUAURA] Starting FastAPI backend on http://localhost:8000 ...`);
  startProcess(
    'backend',
    pythonBin,
    ['-m', 'uvicorn', 'app.main:app', '--host', '0.0.0.0', '--port', '8000', '--reload'],
    backendDir
  );
}

if (!backendOnly) {
  console.log('[NEUAURA] Starting Vite frontend on http://localhost:5173 ...');
  const npmCmd = isWin ? 'npm.cmd' : 'npm';
  startProcess('frontend', npmCmd, ['run', 'dev'], path.join(rootDir, 'frontend'));
}
