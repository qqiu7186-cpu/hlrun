import { useEffect, useState } from 'react';
import { apiGet, apiPost } from '../api';
import { Job, TemplateData } from '../types';
import { navigate } from '../router';
import { JobProgressCard } from '../components/JobPanel';
import { ArrowLeft, Play, RotateCcw, ShieldCheck } from 'lucide-react';

const FILE_ORDER = ['policy.py', 'controller.py', 'state_detector.py', 'config.yaml', 'tests/test_policy.py'];

export function NewExperimentPage() {
  const [tpl, setTpl] = useState<TemplateData | null>(null);
  const [env, setEnv] = useState<'breakout' | 'ant' | 'dispatch' | 'custom' | 'gym'>('dispatch');
  const [gymId, setGymId] = useState('gym:CartPole-v1');
  const [domainPrompt, setDomainPrompt] = useState('');
  const [direction, setDirection] = useState<'maximize' | 'minimize'>('maximize');
  const [fitnessMetric, setFitnessMetric] = useState('score_mean');
  const [successMinReturn, setSuccessMinReturn] = useState(475);
  const [minImprovementPct, setMinImprovementPct] = useState(0.5);
  const [customEnvSpec, setCustomEnvSpec] = useState('examples/custom_env_plugin.py:InventoryReplenishmentEnv');
  const [constraintsText, setConstraintsText] = useState('{"kpi_on_time_rate": ">=0.35", "illegal_actions": "<=0"}');
  const [name, setName] = useState('');
  const [seeds, setSeeds] = useState('1..10');
  const [holdoutSeeds, setHoldoutSeeds] = useState('1000..1009');
  const [auditSeeds, setAuditSeeds] = useState('2000..2009');
  const [disableHoldout, setDisableHoldout] = useState(false);

  const [policyMode, setPolicyMode] = useState<'template' | 'custom'>('template');
  const [files, setFiles] = useState<Record<string, string>>({});
  const [activeFile, setActiveFile] = useState('controller.py');

  const [sandbox, setSandbox] = useState<'local' | 'docker'>('local');
  const [image, setImage] = useState('python:3.12-slim');
  const [maxWorkers, setMaxWorkers] = useState(4);

  const [agent, setAgent] = useState<'demo' | 'command' | 'session' | 'api'>('api');
  const [apiBaseUrl, setApiBaseUrl] = useState('https://api.deepseek.com/v1');
  const [apiModel, setApiModel] = useState('deepseek-chat');
  const [apiKeyEnv, setApiKeyEnv] = useState('DEEPSEEK_API_KEY');
  const [apiKey, setApiKey] = useState('');
  const [command, setCommand] = useState('claude -p --output-format json --permission-mode acceptEdits');
  const [maxIterations, setMaxIterations] = useState(3);
  const [branches, setBranches] = useState(1);
  const [parentStrategy, setParentStrategy] = useState('best');
  const [smokeSeeds, setSmokeSeeds] = useState(0);

  const [minMeanDelta, setMinMeanDelta] = useState<number | null>(2);
  const [maxWorstRegression, setMaxWorstRegression] = useState(0);
  const [maxHoldoutRegression, setMaxHoldoutRegression] = useState(25);
  const [maxEnvSteps, setMaxEnvSteps] = useState(10_000_000);
  const [maxApiCost, setMaxApiCost] = useState('');

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submittedJobId, setSubmittedJobId] = useState<string | null>(null);
  const [trackedJob, setTrackedJob] = useState<Job | null>(null);
  const [autoJump, setAutoJump] = useState(true);

  useEffect(() => {
    const apiEnv = env === 'gym' ? 'generic' : ((env === 'ant' || env === 'breakout') ? env : 'dispatch');
    apiGet<TemplateData>(`/api/template?env=${apiEnv}`).then((t) => {
      setTpl(t);
      setFiles(t.files);
    }).catch((e) => setError(e.message));
  }, [env]);

  const selectEnv = (next: 'breakout' | 'ant' | 'dispatch' | 'custom' | 'gym') => {
    setEnv(next);
    setPolicyMode('template');
    if (next === 'gym') {
      setMinMeanDelta(null);
      setMaxWorstRegression(0);
      setMaxHoldoutRegression(0);
      setConstraintsText('{"illegal_actions": "<=0"}');
      setDomainPrompt("Gymnasium 经典控制环境 CartPole-v1：obs['obs'] 为 [小车位置 x (±2.4m), 小车速度 v, 杆角度 theta (±0.2095 rad), 角速度 omega]；动作 0 向左、1 向右推车。每步存活奖励 +1，总回报即存活步数（上限 500）。early_termination 表示角度或位置超界；time_limit 表示存活满 500 步。目标是让小车位置居中且杆子保持直立。");
      setFitnessMetric('score_mean');
      setDirection('maximize');
      return;
    }
    setDirection('maximize');
    setFitnessMetric('score_mean');
    if (next === 'ant') {
      setMinMeanDelta(5); setMaxHoldoutRegression(80); setMaxWorstRegression(0);
      setConstraintsText('{"illegal_actions": "<=0"}');
    } else if (next === 'dispatch') {
      setMinMeanDelta(500); setMaxHoldoutRegression(8000); setMaxWorstRegression(-2000);
      setConstraintsText('{"kpi_on_time_rate": ">=0.35", "illegal_actions": "<=0"}');
    } else if (next === 'custom') {
      setMinMeanDelta(50); setMaxHoldoutRegression(5000); setMaxWorstRegression(-50000);
      setConstraintsText('{"kpi_fill_rate": ">=0.8"}');
    } else {
      setMinMeanDelta(2); setMaxHoldoutRegression(25); setMaxWorstRegression(0);
      setConstraintsText('{"illegal_actions": "<=0"}');
    }
  };

  const applyApiProvider = (kind: 'deepseek' | 'openai' | 'qwen' | 'ollama') => {
    setAgent('api');
    if (kind === 'deepseek') { setApiBaseUrl('https://api.deepseek.com/v1'); setApiModel('deepseek-chat'); setApiKeyEnv('DEEPSEEK_API_KEY'); }
    if (kind === 'openai') { setApiBaseUrl('https://api.openai.com/v1'); setApiModel('gpt-4o-mini'); setApiKeyEnv('OPENAI_API_KEY'); }
    if (kind === 'qwen') { setApiBaseUrl('https://dashscope.aliyuncs.com/compatible-mode/v1'); setApiModel('qwen-plus'); setApiKeyEnv('DASHSCOPE_API_KEY'); }
    if (kind === 'ollama') { setApiBaseUrl('http://127.0.0.1:11434/v1'); setApiModel('qwen2.5-coder:7b'); setApiKeyEnv('OLLAMA_NO_KEY'); }
  };

  useEffect(() => {
    if (!submittedJobId) return;
    const t = window.setInterval(async () => {
      try {
        const j = await apiGet<Job>(`/api/jobs/${submittedJobId}`);
        setTrackedJob(j);
        if (autoJump && j.experiment_id) {
          window.clearInterval(t);
          navigate(`/exp/${j.experiment_id}?tab=monitor&job=${j.job_id}`);
        }
      } catch {
        // keep polling
      }
    }, 700);
    return () => clearInterval(t);
  }, [submittedJobId, autoJump]);

  const applyPreset = (kind: 'demo' | 'claude' | 'codex' | 'local' | 'session' | 'api') => {
    if (kind === 'api') { applyApiProvider('deepseek'); return; }
    if (kind === 'demo') { setAgent('demo'); return; }
    if (kind === 'session') { setAgent('session'); return; }
    setAgent('command');
    if (kind === 'claude') setCommand('claude -p --output-format json --permission-mode acceptEdits');
    if (kind === 'codex') setCommand('codex exec -');
    if (kind === 'local') setCommand('python3 examples/custom_agent.py');
  };

  const handleSubmit = async () => {
    setError(null);
    setSubmitting(true);
    try {
      const payload: Record<string, any> = {
        name: name.trim() || undefined,
        env: env === 'custom' ? customEnvSpec.trim() : env === 'gym' ? (gymId.trim().startsWith('gym:') ? gymId.trim() : `gym:${gymId.trim()}`) : env,
        seeds,
        holdout_seeds: holdoutSeeds,
        audit_seeds: auditSeeds,
        disable_holdout: disableHoldout,
        sandbox,
        image,
        max_workers: maxWorkers,
        agent,
        command,
        max_iterations: maxIterations,
        branches,
        parent_strategy: parentStrategy,
        smoke_seeds: smokeSeeds,
        min_mean_delta: minMeanDelta,
        max_worst_regression: maxWorstRegression,
        max_holdout_regression: (env === 'gym' ? null : maxHoldoutRegression),
        max_env_steps: maxEnvSteps,
        max_api_cost_usd: maxApiCost.trim() ? parseFloat(maxApiCost) : null,
      };
      if (agent === 'api') {
        payload.api_model = apiModel;
        payload.api_base_url = apiBaseUrl;
        payload.api_key_env = apiKeyEnv;
        if (apiKey.trim()) payload.api_key = apiKey.trim();
      }
      if (constraintsText.trim()) {
        const parsedC = JSON.parse(constraintsText);
        if (!parsedC || typeof parsedC !== 'object' || Array.isArray(parsedC)) throw new Error('约束规则必须是 JSON 对象');
        payload.constraints = parsedC;
      }
      if (env === 'gym' || env === 'custom') {
        payload.task_spec = {
          domain_prompt: domainPrompt,
          direction,
          fitness_metric: fitnessMetric || 'score_mean',
          success_min_return: env === 'gym' ? successMinReturn : undefined,
          min_improvement_pct: (minImprovementPct || 0) / 100,
          min_mean_delta: null,
          max_worst_regression: null,
          max_holdout_regression: null,
          template: env === 'gym' ? 'generic_policy' : (policyMode === 'custom' ? undefined : 'dispatch_policy'),
          kpi_labels: { episode_return: '单局累计回报', mean_reward: '平均每步奖励' },
        };
      }
      if (policyMode === 'custom') {
        payload.policy_files = files;
      }
      const job = await apiPost<Job>('/api/experiments', payload);
      setSubmittedJobId(job.job_id);
      setTrackedJob(job);
    } catch (e: any) {
      setError(e.message || String(e));
    } finally {
      setSubmitting(false);
    }
  };

  const fileKeys = Array.from(new Set([...FILE_ORDER.filter((k) => files[k] !== undefined), ...Object.keys(files).filter((k) => !FILE_ORDER.includes(k))]));

  return (
    <div>
      <div className="flex-between wrap gap-sm mb-md">
        <div>
          <button className="btn btn-ghost btn-sm mb-xs" onClick={() => navigate('/overview')}><ArrowLeft size={14} /> 返回总览</button>
          <h1 className="page-title mb-0">新建启发式进化实验</h1>
        </div>
        <label className="checkbox-inline text-sm muted">
          <input type="checkbox" checked={autoJump} onChange={(e) => setAutoJump(e.target.checked)} /> 实验初始化后自动进入运行监控
        </label>
      </div>

      {error && <div className="error-box mb-md">{error}</div>}

      {trackedJob && (
        <div className="panel highlight-panel mb-md">
          <div className="flex-between mb-sm">
            <b className="text-green">任务已提交到平台队列</b>
            {trackedJob.experiment_id && (
              <button className="btn btn-primary btn-sm" onClick={() => navigate(`/exp/${trackedJob.experiment_id}?tab=monitor&job=${trackedJob.job_id}`)}>
                立即进入实验监控
              </button>
            )}
          </div>
          <JobProgressCard job={trackedJob} />
        </div>
      )}

      <div className="form-grid">
        <div className="panel">
          <h2 className="panel-title">1. 环境与初始策略</h2>
          <div className="seg-group mb-md" style={{ width: '100%' }}>
            <button className={`seg-btn ${env === 'dispatch' ? 'active' : ''}`} onClick={() => selectEnv('dispatch')}>工业排产调度 (dispatch)</button>
            <button className={`seg-btn ${env === 'breakout' ? 'active' : ''}`} onClick={() => selectEnv('breakout')}>2D 打砖块</button>
            <button className={`seg-btn ${env === 'ant' ? 'active' : ''}`} onClick={() => selectEnv('ant')}>3D 四足 (MuJoCo Ant)</button>
            <button className={`seg-btn ${env === 'gym' ? 'active' : ''}`} onClick={() => selectEnv('gym')}>Gymnasium 环境</button>
            <button className={`seg-btn ${env === 'custom' ? 'active' : ''}`} onClick={() => selectEnv('custom')}>自定义环境插件</button>
          </div>
          <div className="form-row">
            <label>实验名称（可选，英文/数字/短横线）</label>
            <input value={name} onChange={(e) => setName(e.target.value)} placeholder={env === 'ant' ? '例如 ant-gait-01（留空自动生成）' : '例如 breakout-exp-01（留空自动生成）'} />
          </div>
          {env === 'custom' && (
            <div className="form-row mb-sm">
              <label>自定义环境 Python 文件与类名（格式：模块路径.py:类名，支持仓库相对路径或绝对路径，须继承 hlrun.envs.Environment）</label>
              <input className="mono text-xs" value={customEnvSpec} onChange={(e) => setCustomEnvSpec(e.target.value)} />
              <span className="muted text-xs">下方策略模板使用 `observation['actions']` 候选动作索引接口，默认模板即可直接对接自定义环境。示例插件路径已预填。</span>
            </div>
          )}
          {env === 'gym' && (
            <>
              <div className="form-row mb-sm">
                <label>Gymnasium 环境 ID（支持任何 Discrete / Box 动作空间的 Gymnasium 环境）</label>
                <input className="mono" value={gymId} onChange={(e) => setGymId(e.target.value)} placeholder="gym:CartPole-v1 或 gym:MountainCar-v0 或 gym:HalfCheetah-v5" />
              </div>
              <div className="form-row mb-sm">
                <label>达标单局回报阈值 success_min_return（单局回报 ≥ 该值记为成功）</label>
                <input type="number" value={successMinReturn} onChange={(e) => setSuccessMinReturn(Number(e.target.value))} />
              </div>
            </>
          )}
          {(env === 'gym' || env === 'custom') && (
            <div className="form-row mb-sm">
              <label>领域背景与动力学/业务规则提示（domain_prompt，将完整提供给 Coding Agent）</label>
              <textarea rows={4} value={domainPrompt} onChange={(e) => setDomainPrompt(e.target.value)} placeholder="描述环境状态含义、物理规律、动作含义与业务目标，帮助 LLM 写出符合领域机理的启发式规则" />
            </div>
          )}
          <div className="physics-box text-xs muted mb-md">
            {env === 'dispatch' ? (
              <>
                <div><b className="text-slate">业务场景：</b><code>dispatch</code> 动态工单派工与产线排产（纯 Python 离散事件物理，零依赖）</div>
                <div className="mt-xs">4 台异构机台（含 1.25x 快机）· 换产品型号有 3 tick 准备时间 · 工单有交期、优先级（加急单价值高）· 动作 = 候选派工/暂缓下标。</div>
                <div className="mt-xs text-blue">评分 = 完工价值收入 − 拖期罚款 − 换线成本 − 在制品积压损失；隐藏 holdout 模拟旺季订单潮（到达更快、交期更紧）防止规则只适应平稳期。</div>
              </>
            ) : env === 'breakout' ? (
              <>
                <div><b className="text-slate">仿真环境：</b><code>breakout</code>（纯 Python 确定性 2D 物理）</div>
                <div className="mt-xs">
                  画面 400×300 · 最大步数钉死 {tpl?.physics.max_steps ?? 3600} · 动作 ∈ {'{-1, 0, 1}'} · 分数 = 击砖得分
                </div>
              </>
            ) : env === 'gym' ? (
              <>
                <div><b className="text-slate">通用 Gymnasium 适配：</b><code>{gymId}</code>（离散或连续动作空间自动映射）</div>
                <div className="mt-xs">local 沙盒自动使用项目 <code>.venv-gym</code> 的 Python 解释器运行物理环境（主平台保持零依赖）；隐藏 holdout 在未见种子上评估泛化。</div>
              </>
            ) : env === 'custom' ? (
              <>
                <div><b className="text-slate">自定义插件：</b><code>Environment</code> 接口插件（外部文件存放在策略仓库之外，Agent 无法修改环境逻辑）</div>
                <div className="mt-xs">支持业务 KPI（episode_kpis）进入证据包与硬约束门禁；下方领域背景会原样注入 Agent Prompt。</div>
              </>
            ) : (
              <>
                <div><b className="text-slate">仿真环境：</b><code>mujoco_ant</code>（MuJoCo 4.2 真实 3D 刚体接触动力学）</div>
                <div className="mt-xs">
                  动作 = <b>8 维连续关节力矩向量</b>（每维 [-1, 1]） · 回合 400 步 · 分数 = 净前进距离厘米数（摔倒额外 -250）· 通关阈值 6.5m
                </div>
                <div className="mt-xs text-blue">
                  具身防过拟合：dev 开启摩擦/质量域随机化；隐藏 holdout 自动叠加<strong>物理域偏移</strong>（更滑地面 + 更重躯干）且分数永不发给 Agent。
                </div>
                <div className="mt-xs">local 沙盒自动使用项目 <code>.venv-3d</code> 的 Python 3.12 解释器；如选 docker，镜像需自行预装 mujoco 与 numpy（可用 docker/Dockerfile.mujoco 构建）。</div>
              </>
            )}
            <div className="mt-xs text-amber">核心环境与计分规则对 Agent 只读；策略不接收环境 seed，也无法调用 open() / os。</div>
          </div>
          <div className="seg-group mb-sm">
            <button className={`seg-btn ${policyMode === 'template' ? 'active' : ''}`} onClick={() => setPolicyMode('template')}>使用内置基线策略</button>
            <button className={`seg-btn ${policyMode === 'custom' ? 'active' : ''}`} onClick={() => setPolicyMode('custom')}>自定义初始策略代码</button>
          </div>
          {policyMode === 'template' ? (
            <p className="muted text-sm">
              {env === 'gym'
                ? '默认使用通用线性状态反馈基线模板（generic_policy，自动适配离散/连续动作空间），交由 Coding Agent 演化控制律。'
                : env === 'dispatch' || env === 'custom'
                ? '默认使用通用候选动作索引模板作为初始策略（FIFO/中间档基线），交由下方选择的 Coding Agent 或模型 API 自主设计业务规则。'
                : env === 'ant'
                  ? '初始策略为四腿同相小幅晃动（基线 v1）。'
                  : '初始策略只追踪球的当前横坐标（TrackBallController），作为所有后续版本的对比基线 v1。'}
            </p>
          ) : (
            <div className="code-editor-box">
              <div className="editor-tabs">
                {fileKeys.map((k) => (
                  <button key={k} className={`editor-tab ${activeFile === k ? 'active' : ''}`} onClick={() => setActiveFile(k)}>{k}</button>
                ))}
                {tpl && (
                  <button className="btn btn-ghost btn-xs ml-auto" onClick={() => setFiles(tpl.files)}><RotateCcw size={12} /> 重置模板</button>
                )}
              </div>
              <textarea
                className="code-textarea"
                spellCheck={false}
                value={files[activeFile] ?? ''}
                onChange={(e) => setFiles((prev) => ({ ...prev, [activeFile]: e.target.value }))}
                rows={16}
              />
            </div>
          )}
        </div>

        <div className="panel">
          <h2 className="panel-title">2. 目标规范、种子划分与门禁阈值</h2>
          {(env === 'gym' || env === 'custom') && (
            <div className="three-col-form mb-md">
              <div className="form-row">
                <label>优化方向</label>
                <select value={direction} onChange={(e) => setDirection(e.target.value as 'maximize' | 'minimize')}>
                  <option value="maximize">最大化 (maximize)</option>
                  <option value="minimize">最小化 (minimize)</option>
                </select>
              </div>
              <div className="form-row">
                <label>适应度指标名（score_mean 或 kpi_业务指标）</label>
                <input className="mono" value={fitnessMetric} onChange={(e) => setFitnessMetric(e.target.value)} placeholder="score_mean 或 kpi_holding_cost" />
              </div>
              <div className="form-row">
                <label>最小相对提升 (%)（父代适应度相对提升阈值）</label>
                <input type="number" step="0.1" value={minImprovementPct} onChange={(e) => setMinImprovementPct(Number(e.target.value))} />
              </div>
            </div>
          )}
          <div className="three-col-form">
            <div className="form-row">
              <label title="开发集种子（Agent 可见）">Dev 开发种子</label>
              <input value={seeds} onChange={(e) => setSeeds(e.target.value)} />
            </div>
            <div className="form-row">
              <label title="隐藏留出种子，仅平台晋升门禁用">Holdout 留出种子</label>
              <input value={holdoutSeeds} onChange={(e) => setHoldoutSeeds(e.target.value)} disabled={disableHoldout} />
            </div>
            <div className="form-row">
              <label title="审计种子（封存备用）">Audit 审计种子</label>
              <input value={auditSeeds} onChange={(e) => setAuditSeeds(e.target.value)} disabled={disableHoldout} />
            </div>
          </div>
          <label className="checkbox-inline text-xs muted mb-md">
            <input type="checkbox" checked={disableHoldout} onChange={(e) => setDisableHoldout(e.target.checked)} /> 暂不启用隐藏留出晋升门禁（不推荐正式实验使用）
          </label>
          {env !== 'gym' ? (
            <div className="three-col-form mt-sm">
              <div className="form-row">
                <label>Dev 最小均分提升门槛</label>
                <input type="number" step="0.5" value={minMeanDelta ?? 0} onChange={(e) => setMinMeanDelta(parseFloat(e.target.value))} />
              </div>
              <div className="form-row">
                <label>最差分允许回退上限</label>
                <input type="number" step="1" value={maxWorstRegression} onChange={(e) => setMaxWorstRegression(parseFloat(e.target.value))} />
              </div>
              <div className="form-row">
                <label>Holdout 最大允许跌幅</label>
                <input type="number" step="1" value={maxHoldoutRegression} onChange={(e) => setMaxHoldoutRegression(parseFloat(e.target.value))} disabled={disableHoldout} />
              </div>
            </div>
          ) : (
            <p className="text-xs muted mt-sm">晋升门禁由上方「最小相对提升 (%)」+ 硬约束一票否决 + 隐藏留出集泛化共同决定，不强制单局最差种子分门槛。</p>
          )}
          <div className="form-row mt-sm mb-sm">
            <label>硬性业务约束 JSON（违反任一条一票否决回滚）</label>
            <input className="mono text-xs" value={constraintsText} onChange={(e) => setConstraintsText(e.target.value)} placeholder='例如 {"kpi_on_time_rate": ">=0.35", "illegal_actions": "<=0"}' />
          </div>
          <div className="three-col-form mt-sm">
            <div className="form-row">
              <label>沙盒后端</label>
              <select value={sandbox} onChange={(e) => setSandbox(e.target.value as any)}>
                <option value="local">本地沙盒 (local)</option>
                <option value="docker">Docker 隔离 (docker)</option>
              </select>
            </div>
            <div className="form-row">
              <label>Docker 镜像</label>
              <input value={image} onChange={(e) => setImage(e.target.value)} disabled={sandbox === 'local'} />
            </div>
            <div className="form-row">
              <label>并行 worker 数</label>
              <input type="number" min={1} max={16} value={maxWorkers} onChange={(e) => setMaxWorkers(parseInt(e.target.value, 10))} />
            </div>
          </div>
          <div className="two-col-form mt-sm">
            <div className="form-row">
              <label>累计环境步数预算（含评估与留出）</label>
              <input type="number" value={maxEnvSteps} onChange={(e) => setMaxEnvSteps(parseInt(e.target.value, 10))} />
            </div>
            <div className="form-row">
              <label>LLM API 美元预算上限（留空不限）</label>
              <input type="number" step="0.5" value={maxApiCost} onChange={(e) => setMaxApiCost(e.target.value)} placeholder="例如 10" />
            </div>
          </div>
        </div>
      </div>

      <div className="panel mt-md">
        <h2 className="panel-title">3. Coding Agent 与多分支进化设置</h2>
        <div className="flex-wrap gap-xs mb-md">
          <button className={`btn btn-sm ${agent === 'api' ? 'btn-primary' : 'btn-ghost'}`} onClick={() => applyPreset('api')}>模型 API 直连（全自动推荐落地）</button>
          <button className={`btn btn-sm ${agent === 'session' ? 'btn-primary' : 'btn-ghost'}`} onClick={() => applyPreset('session')}>外部会话桥 (Session)</button>
                    <button className={`btn btn-sm ${agent === 'demo' ? 'btn-primary' : 'btn-ghost'}`} onClick={() => applyPreset('demo')}>内置自检 Agent（预设剧本）</button>
          <button className={`btn btn-sm ${agent === 'command' && command.startsWith('claude') ? 'btn-primary' : 'btn-ghost'}`} onClick={() => applyPreset('claude')}>Claude Code</button>
          <button className={`btn btn-sm ${agent === 'command' && command.startsWith('codex') ? 'btn-primary' : 'btn-ghost'}`} onClick={() => applyPreset('codex')}>Codex CLI</button>
          <button className={`btn btn-sm ${agent === 'command' && command.includes('custom_agent') ? 'btn-primary' : 'btn-ghost'}`} onClick={() => applyPreset('local')}>示例外部脚本</button>
        </div>
        {agent === 'api' ? (
          <div className="mb-md">
            <div className="flex-wrap gap-xs mb-sm">
              <button className="btn btn-ghost btn-xs" onClick={() => applyApiProvider('deepseek')}>DeepSeek</button>
              <button className="btn btn-ghost btn-xs" onClick={() => applyApiProvider('openai')}>OpenAI</button>
              <button className="btn btn-ghost btn-xs" onClick={() => applyApiProvider('qwen')}>通义千问</button>
              <button className="btn btn-ghost btn-xs" onClick={() => applyApiProvider('ollama')}>本地 Ollama / vLLM</button>
            </div>
            <div className="three-col-form">
              <div className="form-row">
                <label>模型名称</label>
                <input className="mono text-xs" value={apiModel} onChange={(e) => setApiModel(e.target.value)} />
              </div>
              <div className="form-row">
                <label>OpenAI 兼容 Base URL</label>
                <input className="mono text-xs" value={apiBaseUrl} onChange={(e) => setApiBaseUrl(e.target.value)} />
              </div>
              <div className="form-row">
                <label>API Key 环境变量名</label>
                <input className="mono text-xs" value={apiKeyEnv} onChange={(e) => setApiKeyEnv(e.target.value)} />
              </div>
            </div>
            <div className="form-row mt-sm">
              <label>临时 API 密钥（可选；只填环境变量名更安全。此处输入仅保存在后台进程内存，绝不写入磁盘账本）</label>
              <input type="password" value={apiKey} onChange={(e) => setApiKey(e.target.value)} placeholder="留空则从上面指定的环境变量读取密钥" autoComplete="off" />
            </div>
            <div className="info-box text-xs mt-sm">
              落地机制：平台把证据包与策略完整源码发给模型 → 模型返回文件内容 JSON → 平台检查路径白名单/静态源码审计并直接写入工作树 → 平台根据真实 git diff 自动生成变更清单 → 本地单测与源码审计若失败会自动回喂报错让模型修复（最多 1–2 次）→ 沙盒评估与硬约束门禁（隐藏 holdout 也会校验约束，防止旺季崩盘的规则蒙混过关）→ 记录 token 成本并受总预算保护。
            </div>
          </div>
        ) : agent === 'session' ? (
          <div className="info-box text-sm mb-md">
            真 Heuristic Learning 模式：平台为每轮生成独立策略工作树与证据包（写入 <code>~/.hlrun/hl_sessions/</code> 下对应桥接目录的 <code>TASK.md</code> 和 <code>evidence.json</code>），随后等待外部 Coding Agent 会话改代码并写入 <code>proposal.json</code> 与 <code>DONE</code>，平台自动跑沙盒测试、门禁和版本提交或回滚。适合接入你已有的 Codex / Claude / 自研 Agent 会话。
          </div>
        ) : agent === 'demo' ? (
          <div className="info-box text-sm mb-md">
            DemoAgent 会依次演示：① 提出墙面反射落点混合预测（通常显著提升并晋升 v2）→ ② 提出过拟合侧偏方案（被门禁拒绝并回滚）→ ③ 行为保持重构（复杂度降低后晋升 v3）→ 报告收敛。全程无需 LLM API。
          </div>
        ) : (
          <div className="form-row mb-md">
            <label>外部 Coding Agent 命令（prompt 通过 stdin 输入，Agent 在当前策略 worktree 编辑文件并输出 JSON 提案）</label>
            <input className="mono" value={command} onChange={(e) => setCommand(e.target.value)} />
          </div>
        )}
        <div className="five-col-form">
          <div className="form-row">
            <label>最大进化轮数（0=仅跑基线）</label>
            <input type="number" min={0} max={50} value={maxIterations} onChange={(e) => setMaxIterations(parseInt(e.target.value, 10))} />
          </div>
          <div className="form-row">
            <label>每轮并行分支数</label>
            <input type="number" min={1} max={8} value={branches} onChange={(e) => setBranches(parseInt(e.target.value, 10))} />
          </div>
          <div className="form-row">
            <label>父代选择策略</label>
            <select value={parentStrategy} onChange={(e) => setParentStrategy(e.target.value)}>
              <option value="best">best（当前 champion）</option>
              <option value="score_child_prop">score_child_prop（分数×子代惩罚）</option>
              <option value="tournament">tournament（锦标赛抽样）</option>
                        <option value="random">random</option>
            </select>
          </div>
          <div className="form-row">
            <label>可选 Smoke 种子数</label>
            <input type="number" min={0} max={10} value={smokeSeeds} onChange={(e) => setSmokeSeeds(parseInt(e.target.value, 10))} />
          </div>
          <div className="form-row">
            <label>基线是否计算封存留出</label>
            <div className="muted text-xs" style={{ paddingTop: 10 }}><ShieldCheck size={14} /> 由控制器托管</div>
          </div>
        </div>
      </div>

      <div className="flex-center justify-end gap-sm mt-lg">
        <button className="btn btn-ghost" onClick={() => navigate('/overview')}>取消</button>
        <button className="btn btn-primary btn-lg" disabled={submitting || !!submittedJobId} onClick={handleSubmit}>
          <Play size={18} /> {submitting ? '提交中…' : submittedJobId ? '已提交任务' : '创建实验并启动进化'}
        </button>
      </div>
    </div>
  );
}
