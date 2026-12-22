import {
  Component,
  lazy,
  Suspense,
  type ChangeEvent,
  type FormEvent,
  useEffect,
  useRef,
  useState,
} from "react";
import type { ErrorInfo, ReactNode } from "react";
import {
  Box,
  Check,
  ChevronDown,
  ChevronLeft,
  CircleHelp,
  FileBox,
  FolderOpen,
  LoaderCircle,
  LogOut,
  Maximize2,
  Minimize2,
  MousePointer2,
  RotateCcw,
  Sun,
  Upload,
  X,
} from "lucide-react";
import { api, ApiError, type ModelFile, type User } from "./api";
import AdminManagement from "./AdminManagement";

const ModelViewer = lazy(() => import("./ModelViewer"));
const DEFAULT_LIGHT_POSITION: [number, number, number] = [4, 6, 5];
const DEFAULT_ENVIRONMENT_INTENSITY = 0.1;
const DEFAULT_KEY_INTENSITY = 2.2;
const DEFAULT_SHOW_GROUND_PLANE = true;
const DEFAULT_GROUND_ROUGHNESS = 0.5;
const DEFAULT_GROUND_OPACITY = 0.95;
const DEFAULT_GROUND_POSITION_Y = -1.12;
const DEFAULT_SHOW_GRID = false;
const LIGHT_AXES = [
  { label: "X", index: 0 },
  { label: "Y", index: 1 },
  { label: "Z", index: 2 },
] as const;

interface ViewerErrorBoundaryProps {
  children: ReactNode;
  onError: () => void;
}

interface ViewerErrorBoundaryState {
  failed: boolean;
}

class ViewerErrorBoundary extends Component<
  ViewerErrorBoundaryProps,
  ViewerErrorBoundaryState
> {
  state: ViewerErrorBoundaryState = { failed: false };

  static getDerivedStateFromError(): ViewerErrorBoundaryState {
    return { failed: true };
  }

  componentDidCatch(_error: Error, _info: ErrorInfo) {
    this.props.onError();
  }

  render() {
    return this.state.failed ? null : this.props.children;
  }
}

interface SelectedModel {
  name: string;
  source: string;
  local: boolean;
}

function App() {
  const [user, setUser] = useState<User | null>(null);
  const [models, setModels] = useState<ModelFile[]>([]);
  const [selected, setSelected] = useState<SelectedModel | null>(null);
  const [isSigningIn, setIsSigningIn] = useState(false);
  const [isSigningUp, setIsSigningUp] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const [isLoadingModels, setIsLoadingModels] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [loadError, setLoadError] = useState("");
  const [viewerRevision, setViewerRevision] = useState(0);
  const [lightPosition, setLightPosition] = useState<[number, number, number]>([
    ...DEFAULT_LIGHT_POSITION,
  ]);
  const [keyIntensity, setKeyIntensity] = useState(DEFAULT_KEY_INTENSITY);
  const [environmentIntensity, setEnvironmentIntensity] = useState(
    DEFAULT_ENVIRONMENT_INTENSITY,
  );
  const [showGroundPlane, setShowGroundPlane] = useState(
    DEFAULT_SHOW_GROUND_PLANE,
  );
  const [groundRoughness, setGroundRoughness] = useState(
    DEFAULT_GROUND_ROUGHNESS,
  );
  const [groundOpacity, setGroundOpacity] = useState(DEFAULT_GROUND_OPACITY);
  const [groundPositionY, setGroundPositionY] = useState(
    DEFAULT_GROUND_POSITION_Y,
  );
  const [showGrid, setShowGrid] = useState(DEFAULT_SHOW_GRID);
  const [isLightingOpen, setIsLightingOpen] = useState(false);
  const [isManagementOpen, setIsManagementOpen] = useState(false);
  const [isLibraryCollapsed, setIsLibraryCollapsed] = useState(false);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const fileInput = useRef<HTMLInputElement>(null);
  const localUrl = useRef<string | null>(null);

  useEffect(() => {
    api
      .me()
      .then(setUser)
      .catch((cause: unknown) => {
        if (!(cause instanceof ApiError && cause.status === 401)) {
          setError(errorMessage(cause));
        }
      })
      .finally(() => setIsLoading(false));
    return () => {
      if (localUrl.current) URL.revokeObjectURL(localUrl.current);
    };
  }, []);

  useEffect(() => {
    if (isLoading) return;
    setIsLoadingModels(true);
    api
      .models()
      .then((files) => {
        setModels(files);
        setError("");
      })
      .catch((cause: unknown) => setError(errorMessage(cause)))
      .finally(() => setIsLoadingModels(false));
  }, [isLoading, user]);

  useEffect(() => {
    setIsManagementOpen(user?.role === "admin");
  }, [user]);

  useEffect(() => {
    function updateFullscreenState() {
      setIsFullscreen(document.fullscreenElement !== null);
    }

    document.addEventListener("fullscreenchange", updateFullscreenState);
    updateFullscreenState();
    return () =>
      document.removeEventListener("fullscreenchange", updateFullscreenState);
  }, []);

  async function toggleFullscreen() {
    try {
      if (document.fullscreenElement) {
        await document.exitFullscreen();
      } else {
        await document.documentElement.requestFullscreen();
      }
    } catch (cause) {
      setError(errorMessage(cause));
    }
  }

  function chooseLocalFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(".glb")) {
      setError("Choose a .glb file to preview.");
      return;
    }
    if (localUrl.current) URL.revokeObjectURL(localUrl.current);
    const source = URL.createObjectURL(file);
    localUrl.current = source;
    setError("");
    setLoadError("");
    setSelected({ name: file.name, source, local: true });
  }

  async function submitLogin(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setIsSubmitting(true);
    setError("");
    try {
      const signedInUser = await api.login(username, password);
      setUser(signedInUser);
      setPassword("");
      setIsSigningIn(false);
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setIsSubmitting(false);
    }
  }

  async function submitSignup(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    setIsSubmitting(true);
    setError("");
    try {
      const signedUpUser = await api.signup(username, password, confirmPassword);
      setUser(signedUpUser);
      setPassword("");
      setConfirmPassword("");
      setIsSigningIn(false);
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setIsSubmitting(false);
    }
  }

  async function signOut() {
    try {
      await api.logout();
      setUser(null);
      setModels([]);
      setSelected((current) => (current?.local ? current : null));
      setIsSigningIn(false);
      setError("");
    } catch (cause) {
      setError(errorMessage(cause));
    }
  }

  function selectLibraryModel(model: ModelFile) {
    setLoadError("");
    setSelected({
      name: model.name,
      source: api.modelUrl(model.name),
      local: false,
    });
  }

  function handleModelError() {
    setLoadError("This file could not be opened. Check that it is a valid GLB model.");
  }

  function resetView() {
    setViewerRevision((revision) => revision + 1);
    setLoadError("");
  }

  function updateLightPosition(axis: 0 | 1 | 2, value: number) {
    setLightPosition((position) => [
      axis === 0 ? value : position[0],
      axis === 1 ? value : position[1],
      axis === 2 ? value : position[2],
    ]);
  }

  function resetLighting() {
    setLightPosition([...DEFAULT_LIGHT_POSITION]);
    setKeyIntensity(DEFAULT_KEY_INTENSITY);
    setEnvironmentIntensity(DEFAULT_ENVIRONMENT_INTENSITY);
    setShowGroundPlane(DEFAULT_SHOW_GROUND_PLANE);
    setGroundRoughness(DEFAULT_GROUND_ROUGHNESS);
    setGroundOpacity(DEFAULT_GROUND_OPACITY);
    setGroundPositionY(DEFAULT_GROUND_POSITION_Y);
    setShowGrid(DEFAULT_SHOW_GRID);
  }

  const hasSelection = Boolean(selected);

  return (
    <div className="app-shell">
      <header className="topbar">
        <a className="brand" href="/" aria-label="Formspace home">
          <span className="brand-mark"><Box size={19} strokeWidth={1.7} /></span>
          <span className="brand-word">formspace<span className="brand-period">.</span></span>
        </a>
        <div className="topbar-center">
          <span className="live-dot" />
          <span>{isManagementOpen ? "ADMIN MANAGEMENT" : "MODEL WORKSPACE"}</span>
        </div>
        <div className="account-area">
          {user ? (
            <div className="signed-in">
              <span className="avatar">{user.username.slice(0, 1).toUpperCase()}</span>
              <span className="account-name">{user.username}</span>
              {user.role === "admin" && (
                <button
                  className="management-toggle"
                  onClick={() => setIsManagementOpen((open) => !open)}
                  type="button"
                >
                  {isManagementOpen ? "Workspace" : "Manage"}
                </button>
              )}
              <button
                className="icon-button signout-button"
                onClick={signOut}
                title="Sign out"
                aria-label="Sign out"
              >
                <LogOut size={15} />
              </button>
            </div>
          ) : (
            <button
              className={`signin-trigger ${isSigningIn ? "is-open" : ""}`}
              onClick={() => {
                setIsSigningIn((open) => !open);
                setError("");
              }}
            >
              Sign in <ChevronDown size={14} />
            </button>
          )}
          {isSigningIn && !user && (
            <div className="signin-popover">
              <div className="popover-heading">
                <div>
                  <p className="eyebrow">YOUR WORKSPACE</p>
                  <h2>{isSigningUp ? "Set up your account" : "Welcome back"}</h2>
                </div>
                <button
                  className="icon-button"
                  onClick={() => setIsSigningIn(false)}
                  aria-label="Close sign in"
                >
                  <X size={17} />
                </button>
              </div>
              <form
                className="signin-form"
                onSubmit={isSigningUp ? submitSignup : submitLogin}
              >
                <label htmlFor="username">Username</label>
                <input
                  autoComplete="username"
                  autoFocus
                  id="username"
                  onChange={(event) => setUsername(event.target.value)}
                  placeholder="Your username"
                  required
                  value={username}
                />
                <label htmlFor="password">Password</label>
                <input
                  autoComplete={isSigningUp ? "new-password" : "current-password"}
                  id="password"
                  onChange={(event) => setPassword(event.target.value)}
                  placeholder="Your password"
                  required
                  type="password"
                  value={password}
                />
                {isSigningUp && (
                  <>
                    <label htmlFor="confirm-password">Confirm Password</label>
                    <input
                      autoComplete="new-password"
                      id="confirm-password"
                      onChange={(event) => setConfirmPassword(event.target.value)}
                      placeholder="Confirm your password"
                      required
                      type="password"
                      value={confirmPassword}
                    />
                  </>
                )}
                {error && <p className="form-error">{error}</p>}
                <button className="primary-button signin-submit" disabled={isSubmitting}>
                  {isSubmitting ? <LoaderCircle className="spin" size={16} /> : null}
                  {isSigningUp ? "Create account" : "Continue to workspace"}
                </button>
              </form>
              <p className="signin-footnote">
                {isSigningUp
                  ? "Already set up?"
                  : "Have an account provisioned for you?"}{" "}
                <button
                  className="auth-mode-toggle"
                  onClick={() => {
                    setIsSigningUp((signingUp) => !signingUp);
                    setPassword("");
                    setConfirmPassword("");
                    setError("");
                  }}
                  type="button"
                >
                  {isSigningUp ? "Sign in" : "Sign up"}
                </button>
              </p>
            </div>
          )}
        </div>
      </header>

      {user?.role === "admin" && isManagementOpen ? (
        <AdminManagement
          currentUser={user}
          onBack={() => setIsManagementOpen(false)}
        />
      ) : (
      <div className="workspace">
        <aside className={`sidebar ${isLibraryCollapsed ? "sidebar-collapsed" : ""}`}>
          <div className="section-label">YOUR SPACE</div>
          <div className="library-heading">
            <div className="library-title">
              <FolderOpen aria-hidden="true" size={16} />
              <span>Model library</span>
            </div>
            <span className="count-badge">
              {isLoading || isLoadingModels ? "—" : models.length}
            </span>
            <button
              aria-controls="model-library-content"
              aria-expanded={!isLibraryCollapsed}
              aria-label={`${isLibraryCollapsed ? "Expand" : "Collapse"} model library`}
              className="library-toggle"
              onClick={() => setIsLibraryCollapsed((collapsed) => !collapsed)}
              title={`${isLibraryCollapsed ? "Expand" : "Collapse"} model library`}
              type="button"
            >
              <ChevronLeft aria-hidden="true" size={16} />
            </button>
          </div>
          <div
            className="library-content"
            hidden={isLibraryCollapsed}
            id="model-library-content"
          >
            <div className="sidebar-rule" />
            {isLoading || isLoadingModels ? (
              <div className="inline-loading">
                <LoaderCircle className="spin" size={15} /> Loading {user ? "library" : "demo models"}
              </div>
            ) : models.length ? (
              <div className="model-list">
                {models.map((model) => {
                  const active = selected?.name === model.name && !selected.local;
                  return (
                    <button
                      className={`model-row ${active ? "active" : ""}`}
                      key={model.name}
                      onClick={() => selectLibraryModel(model)}
                    >
                      <span className="file-icon"><Box size={15} /></span>
                      <span className="model-name">{model.name.replace(/\.glb$/i, "")}</span>
                      <span className="file-ext">GLB</span>
                    </button>
                  );
                })}
              </div>
            ) : !user ? (
              <div className="library-empty">
                <div className="empty-icon"><FileBox size={19} /></div>
                <p>No demo models yet</p>
                <span>Add .glb files to the demo folder.</span>
                <button className="text-button" onClick={() => setIsSigningIn(true)}>
                  Sign in <span aria-hidden="true">→</span>
                </button>
              </div>
            ) : (
              <div className="library-empty compact-empty">
                <div className="empty-icon"><Box size={18} /></div>
                <p>No models yet</p>
                <span>Add .glb files to your group library.</span>
              </div>
            )}

            <div className="sidebar-bottom">
              <button className="upload-card" onClick={() => fileInput.current?.click()}>
                <span className="upload-icon"><Upload size={16} /></span>
                <span className="upload-copy">
                  <strong>Open a local file</strong>
                  <small>Preview a .glb from your device</small>
                </span>
                <Upload className="upload-arrow" size={14} />
              </button>
              <input
                accept=".glb,model/gltf-binary"
                className="visually-hidden"
                onChange={chooseLocalFile}
                ref={fileInput}
                type="file"
              />
              {selected?.local && (
                <div className="local-selection">
                  <span className="local-dot" />
                  <span title={selected.name}>{selected.name}</span>
                  <button
                    className="mini-close"
                    onClick={() => {
                      if (localUrl.current) URL.revokeObjectURL(localUrl.current);
                      localUrl.current = null;
                      setSelected(null);
                    }}
                    aria-label="Close local model"
                  >
                    <X size={13} />
                  </button>
                </div>
              )}
              <div className="sidebar-footer">
                <CircleHelp size={15} />
                <span>Drag to orbit <i>·</i> Scroll to zoom</span>
              </div>
            </div>
          </div>
        </aside>

        <main className="main-area">
          <div className="canvas-stage">
            <div className="stage-topline">
              <div className="breadcrumbs">
                <span>Workspace</span><span className="crumb-slash">/</span>
                <strong>{selected ? selected.name : "Untitled scene"}</strong>
              </div>
              <div className="stage-tools">
                <span className="render-status"><span /> REALTIME</span>
                <span className="tool-divider" />
                <div className="lighting-control">
                  <button
                    className={`icon-button tool-button ${isLightingOpen ? "tool-button-active" : ""}`}
                    onClick={() => setIsLightingOpen((open) => !open)}
                    title="Lighting controls"
                    aria-label="Lighting controls"
                    aria-expanded={isLightingOpen}
                    aria-controls="lighting-popover"
                  >
                    <Sun size={16} />
                  </button>
                  {isLightingOpen && (
                    <section
                      className="lighting-popover"
                      id="lighting-popover"
                      aria-label="Lighting controls"
                    >
                      <div className="lighting-heading">
                        <div>
                          <span className="eyebrow">SCENE LIGHTING</span>
                          <h2>Key light</h2>
                        </div>
                        <button className="text-button reset-light" onClick={resetLighting}>
                          Reset
                        </button>
                      </div>
                      <label className="lighting-intensity">
                        <span>Environment Reflections</span>
                        <output>{environmentIntensity.toFixed(2)}</output>
                        <input
                          aria-label="Environment Reflections"
                          max="3"
                          min="0"
                          onChange={(event) =>
                            setEnvironmentIntensity(Number(event.target.value))
                          }
                          step="0.05"
                          type="range"
                          value={environmentIntensity}
                        />
                      </label>
                      <label className="lighting-intensity">
                        <span>Key Intensity</span>
                        <output>{keyIntensity.toFixed(2)}</output>
                        <input
                          aria-label="Key Intensity"
                          max="5"
                          min="0"
                          onChange={(event) =>
                            setKeyIntensity(Number(event.target.value))
                          }
                          step="0.1"
                          type="range"
                          value={keyIntensity}
                        />
                      </label>
                      <div className="lighting-position-label">POSITION</div>
                      <div className="lighting-position">
                        {LIGHT_AXES.map(({ label, index }) => (
                          <label className="light-axis" key={label}>
                            <span>{label}</span>
                            <input
                              aria-label={`Light position ${label}`}
                              max="10"
                              min="-10"
                              onChange={(event) =>
                                updateLightPosition(index, Number(event.target.value))
                              }
                              step="0.5"
                              type="range"
                              value={lightPosition[index]}
                            />
                            <output>{lightPosition[index].toFixed(1)}</output>
                          </label>
                        ))}
                      </div>
                      <div className="lighting-position-label">SCENE DISPLAY</div>
                      <div className="ground-plane-toggle-row">
                        <span>Show Grid</span>
                        <button
                          aria-pressed={showGrid}
                          className="ground-plane-toggle"
                          onClick={() => setShowGrid((visible) => !visible)}
                          type="button"
                        >
                          {showGrid ? "Visible" : "Hidden"}
                        </button>
                      </div>
                      <div className="lighting-position-label">STUDIO GROUND PLANE</div>
                      <div className="ground-plane-toggle-row">
                        <span>Show Ground Plane</span>
                        <button
                          aria-pressed={showGroundPlane}
                          className="ground-plane-toggle"
                          onClick={() => setShowGroundPlane((visible) => !visible)}
                          type="button"
                        >
                          {showGroundPlane ? "Visible" : "Hidden"}
                        </button>
                      </div>
                      <label className="lighting-intensity">
                        <span>Ground Plane Position (Y)</span>
                        <output>{groundPositionY.toFixed(2)}</output>
                        <input
                          aria-label="Ground plane vertical position"
                          max="0"
                          min="-2"
                          onChange={(event) =>
                            setGroundPositionY(Number(event.target.value))
                          }
                          step="0.05"
                          type="range"
                          value={groundPositionY}
                        />
                      </label>
                      <label className="lighting-intensity">
                        <span>Specular / Roughness</span>
                        <output>{groundRoughness.toFixed(2)}</output>
                        <input
                          aria-label="Ground plane specular / roughness"
                          max="1"
                          min="0.1"
                          onChange={(event) =>
                            setGroundRoughness(Number(event.target.value))
                          }
                          step="0.05"
                          type="range"
                          value={groundRoughness}
                        />
                      </label>
                      <label className="lighting-intensity">
                        <span>Surface Opacity / Shadow Contrast</span>
                        <output>{groundOpacity.toFixed(2)}</output>
                        <input
                          aria-label="Ground plane surface opacity / shadow contrast"
                          max="1"
                          min="0"
                          onChange={(event) =>
                            setGroundOpacity(Number(event.target.value))
                          }
                          step="0.05"
                          type="range"
                          value={groundOpacity}
                        />
                      </label>
                    </section>
                  )}
                </div>
                <button className="icon-button tool-button" onClick={resetView} title="Reset view" aria-label="Reset view">
                  <RotateCcw size={15} />
                </button>
                <button
                  className="icon-button tool-button"
                  onClick={toggleFullscreen}
                  title={isFullscreen ? "Exit fullscreen" : "Fullscreen"}
                  aria-label={isFullscreen ? "Exit fullscreen" : "Fullscreen"}
                >
                  {isFullscreen ? <Minimize2 size={15} /> : <Maximize2 size={15} />}
                </button>
              </div>
            </div>

            <div className="viewer-wrap">
              <ViewerErrorBoundary key={selected?.source ?? "empty"} onError={handleModelError}>
                <Suspense fallback={null}>
                  <ModelViewer
                    key={`${selected?.source ?? "empty"}-${viewerRevision}`}
                    keyIntensity={keyIntensity}
                    lightPosition={lightPosition}
                    environmentIntensity={environmentIntensity}
                    showGroundPlane={showGroundPlane}
                    groundRoughness={groundRoughness}
                    groundOpacity={groundOpacity}
                    groundPositionY={groundPositionY}
                    showGrid={showGrid}
                    source={selected?.source ?? null}
                  />
                </Suspense>
              </ViewerErrorBoundary>
              {!hasSelection && (
                <div className="viewer-empty-state">
                  <div className="empty-orbit">
                    <div className="orbit-ring orbit-ring-one" />
                    <div className="orbit-ring orbit-ring-two" />
                    <div className="orbit-core"><Box size={29} strokeWidth={1.2} /></div>
                    <span className="orbit-spark spark-one" />
                    <span className="orbit-spark spark-two" />
                  </div>
                  <p className="empty-kicker">A little room to think</p>
                  <h1>Your next model,<br />in a new perspective.</h1>
                  <p className="empty-description">
                    Choose a model from your library or open a<br className="desktop-break" /> GLB file to begin exploring.
                  </p>
                  <div className="empty-actions">
                    {!user && (
                      <button className="primary-button" onClick={() => setIsSigningIn(true)}>
                        Sign in to your library
                      </button>
                    )}
                    <button className="secondary-button" onClick={() => fileInput.current?.click()}>
                      <Upload size={15} /> Open a local file
                    </button>
                  </div>
                </div>
              )}
              {selected && (
                <div className="model-loaded">
                  <span className="loaded-check"><Check size={12} /></span>
                  <span>{selected.local ? "LOCAL FILE" : "LIBRARY MODEL"}</span>
                  <span className="loaded-divider" />
                  <strong>{selected.name}</strong>
                </div>
              )}
              {loadError && (
                <div className="load-error">
                  <span>{loadError}</span>
                  <button onClick={() => setLoadError("")} aria-label="Dismiss error"><X size={14} /></button>
                </div>
              )}
              <div className="interaction-hint"><MousePointer2 size={13} /> DRAG TO ORBIT <span>·</span> SCROLL TO ZOOM</div>
            </div>

            <div className="stage-bottomline">
              <span><span className="bottom-status-dot" /> {selected ? "MODEL READY" : "READY WHEN YOU ARE"}</span>
              <span>FORMSPACE <i>STUDIO</i></span>
            </div>
          </div>
          <footer className="app-footer">
            <span>Thoughtful space for three-dimensional work.</span>
            <span>DESIGNED TO EXPLORE <span className="footer-star">✳</span></span>
          </footer>
        </main>
      </div>
      )}
      {error && !isSigningIn && (
        <div className="toast-error" role="alert">
          <span>{error}</span>
          <button onClick={() => setError("")} aria-label="Dismiss"><X size={15} /></button>
        </div>
      )}
      <span className="sr-only" aria-live="polite">
        {isLoading ? "Checking sign-in status" : user ? `Signed in as ${user.username}` : "Not signed in"}
      </span>
    </div>
  );
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong. Please try again.";
}

export default App;
