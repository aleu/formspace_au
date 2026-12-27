import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
} from "react";
import {
  ArrowLeft,
  Box,
  FolderPlus,
  Link2,
  Shield,
  Trash2,
  Unlink,
  Upload,
  Users,
} from "lucide-react";
import {
  api,
  type ManagedGroup,
  type ManagedModel,
  type ManagedUser,
  type User,
} from "./api";

type ManagementTab = "groups" | "users" | "models";
const NO_GROUP_FILTER = "__no_group__";
const UNLINKED_MODELS_FILTER = "__unlinked__";

function matchesSearch(value: string, query: string): boolean {
  return value.toLowerCase().includes(query.trim().toLowerCase());
}

interface AdminManagementProps {
  currentUser: User;
  onBack: () => void;
}

export default function AdminManagement({
  currentUser,
  onBack,
}: AdminManagementProps) {
  const [activeTab, setActiveTab] = useState<ManagementTab>("groups");
  const [groups, setGroups] = useState<ManagedGroup[]>([]);
  const [users, setUsers] = useState<ManagedUser[]>([]);
  const [models, setModels] = useState<ManagedModel[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isBusy, setIsBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [newGroupName, setNewGroupName] = useState("");
  const [newUsername, setNewUsername] = useState("");
  const [newRole, setNewRole] = useState<User["role"]>("viewer");
  const [newUserGroup, setNewUserGroup] = useState("");
  const [uploadFile, setUploadFile] = useState<File | null>(null);

  const refresh = useCallback(async () => {
    const [nextGroups, nextUsers, nextModels] = await Promise.all([
      api.adminGroups(),
      api.adminUsers(),
      api.adminModels(),
    ]);
    setGroups(nextGroups);
    setUsers(nextUsers);
    setModels(nextModels);
  }, []);

  useEffect(() => {
    refresh()
      .catch((cause: unknown) => setError(errorMessage(cause)))
      .finally(() => setIsLoading(false));
  }, [refresh]);

  async function perform(
    action: () => Promise<unknown>,
    successMessage: string,
  ): Promise<boolean> {
    setIsBusy(true);
    setError("");
    setNotice("");
    try {
      await action();
      setNotice(successMessage);
      try {
        await refresh();
      } catch (cause) {
        setError(`Completed successfully, but the list could not be refreshed: ${errorMessage(cause)}`);
      }
      return true;
    } catch (cause) {
      setError(errorMessage(cause));
      return false;
    } finally {
      setIsBusy(false);
    }
  }

  async function createGroup(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (await perform(() => api.createGroup(newGroupName), "Group created.")) {
      setNewGroupName("");
    }
  }

  async function createUser(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (await perform(
      () => api.createUser(newUsername, newRole, newUserGroup),
      "User provisioned. They can now sign up.",
    )) {
      setNewUsername("");
      setNewRole("viewer");
      setNewUserGroup("");
    }
  }

  async function uploadModel(file: File): Promise<boolean> {
    return perform(() => api.uploadModel(file), "Model uploaded.");
  }

  async function submitModelUpload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!uploadFile) {
      setError("Choose a GLB file to upload.");
      return;
    }
    if (await uploadModel(uploadFile)) {
      setUploadFile(null);
    }
  }

  async function saveUser(username: string, role: User["role"], usergroup: string) {
    await perform(
      () => api.updateUser(username, role, usergroup),
      "User updated.",
    );
  }

  async function removeUser(username: string) {
    if (!window.confirm(`Remove user ${username}?`)) return;
    await perform(() => api.deleteUser(username), "User removed.");
  }

  async function removeGroup(group: ManagedGroup) {
    if (
      group.assigned_users.length > 0
      && !window.confirm(
        `Remove group ${group.name}? The following users will lose group membership: ${group.assigned_users.join(", ")}.`,
      )
    ) {
      return;
    }
    await perform(() => api.deleteGroup(group.name), "Group removed.");
  }

  async function removeModel(model: ManagedModel) {
    const groupCount = model.groups.length;
    const confirmation = groupCount
      ? `Delete ${model.name} and remove its group assignments from ${groupCount} group${groupCount === 1 ? "" : "s"}?`
      : `Delete ${model.name}?`;
    if (!window.confirm(confirmation)) return;
    await perform(() => api.deleteModel(model.name), "Model and group assignments removed.");
  }

  const tabs: { id: ManagementTab; label: string; Icon: typeof Users }[] = [
    { id: "groups", label: "Groups", Icon: FolderPlus },
    { id: "users", label: "Users", Icon: Users },
    { id: "models", label: "Models", Icon: Box },
  ];

  return (
    <main className="management-page">
      <header className="management-header">
        <div>
          <p className="eyebrow">ADMINISTRATION</p>
          <h1>Management</h1>
          <p className="management-subtitle">
            Manage group access, user accounts, and shared model assets.
          </p>
        </div>
        <button className="secondary-button management-back" onClick={onBack} type="button">
          <ArrowLeft size={15} /> Back to workspace
        </button>
      </header>

      <nav className="management-tabs" aria-label="Management sections">
        {tabs.map(({ id, label, Icon }) => (
          <button
            aria-current={activeTab === id ? "page" : undefined}
            className={activeTab === id ? "management-tab active" : "management-tab"}
            key={id}
            onClick={() => setActiveTab(id)}
            type="button"
          >
            <Icon size={15} /> {label}
          </button>
        ))}
      </nav>

      {error && <div className="management-message error" role="alert">{error}</div>}
      {notice && <div className="management-message success" role="status">{notice}</div>}

      {isLoading ? (
        <div className="management-loading">
          <span className="canvas-loader"><span /> Loading management data</span>
        </div>
      ) : (
        <section className="management-panel">
          {activeTab === "groups" && (
            <GroupsPanel
              busy={isBusy}
              groups={groups}
              onCreate={createGroup}
              onDelete={removeGroup}
              value={newGroupName}
              onValueChange={setNewGroupName}
            />
          )}
          {activeTab === "users" && (
            <UsersPanel
              busy={isBusy}
              currentUsername={currentUser.username}
              groups={groups}
              onCreate={createUser}
              onDelete={removeUser}
              onSave={saveUser}
              newRole={newRole}
              onRoleChange={setNewRole}
              newUserGroup={newUserGroup}
              onUserGroupChange={setNewUserGroup}
              newUsername={newUsername}
              onUsernameChange={setNewUsername}
              users={users}
            />
          )}
          {activeTab === "models" && (
            <ModelsPanel
              busy={isBusy}
              groups={groups}
              models={models}
              onDelete={removeModel}
              onUpload={submitModelUpload}
              uploadFile={uploadFile}
              onUploadFileChange={setUploadFile}
              onLink={(group, model) =>
                perform(() => api.linkModel(group, model), "Model assigned to group.")
              }
              onUnlink={(group, model) =>
                perform(() => api.unlinkModel(group, model), "Model removed from group.")
              }
            />
          )}
        </section>
      )}
    </main>
  );
}

function GroupsPanel({
  busy,
  groups,
  onCreate,
  onDelete,
  value,
  onValueChange,
}: {
  busy: boolean;
  groups: ManagedGroup[];
  onCreate: (event: FormEvent<HTMLFormElement>) => void;
  onDelete: (group: ManagedGroup) => void;
  value: string;
  onValueChange: (value: string) => void;
}) {
  const [query, setQuery] = useState("");
  const filteredGroups = groups.filter((group) => matchesSearch(group.name, query));

  return (
    <>
      <div className="management-panel-heading">
        <div>
          <h2>Groups</h2>
          <p>Create groups and manage who has access to each one.</p>
        </div>
        <span className="count-badge">{groups.length}</span>
      </div>
      <form className="management-create-form" onSubmit={onCreate}>
        <label className="sr-only" htmlFor="new-group-name">New group name</label>
        <input
          id="new-group-name"
          maxLength={64}
          onChange={(event) => onValueChange(event.target.value)}
          pattern="[A-Za-z0-9][A-Za-z0-9_-]{0,63}"
          placeholder="e.g. product-team"
          required
          value={value}
        />
        <button className="primary-button" disabled={busy} type="submit">
          <FolderPlus size={15} /> Add group
        </button>
      </form>
      <div className="management-filters">
        <label className="sr-only" htmlFor="group-search">Search groups</label>
        <input
          id="group-search"
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Search groups"
          type="search"
          value={query}
        />
        <p className="management-results-count">
          Showing {filteredGroups.length} of {groups.length}
        </p>
      </div>
      <div className="management-list">
        {filteredGroups.length ? filteredGroups.map((group) => (
          <article className="management-card" key={group.name}>
            <div className="management-card-main">
              <div className="management-card-icon"><FolderPlus size={17} /></div>
              <div>
                <h3>{group.name}</h3>
                <p>
                  {group.assigned_users.length
                    ? `Assigned users: ${group.assigned_users.join(", ")}`
                    : "No users assigned"}
                </p>
              </div>
            </div>
            <button
              aria-label={`Remove group ${group.name}`}
              className="management-icon-button danger"
              disabled={busy}
              onClick={() => onDelete(group)}
              title="Remove group"
              type="button"
            >
              <Trash2 size={15} />
            </button>
          </article>
        )) : (
          <p className="management-empty">
            {groups.length ? "No groups match your search." : "No groups have been created."}
          </p>
        )}
      </div>
    </>
  );
}

function UsersPanel({
  busy,
  currentUsername,
  groups,
  onCreate,
  onDelete,
  onSave,
  newRole,
  onRoleChange,
  newUserGroup,
  onUserGroupChange,
  newUsername,
  onUsernameChange,
  users,
}: {
  busy: boolean;
  currentUsername: string;
  groups: ManagedGroup[];
  onCreate: (event: FormEvent<HTMLFormElement>) => void;
  onDelete: (username: string) => void;
  onSave: (username: string, role: User["role"], usergroup: string) => void;
  newRole: User["role"];
  onRoleChange: (role: User["role"]) => void;
  newUserGroup: string;
  onUserGroupChange: (group: string) => void;
  newUsername: string;
  onUsernameChange: (username: string) => void;
  users: ManagedUser[];
}) {
  const [query, setQuery] = useState("");
  const [roleFilter, setRoleFilter] = useState("");
  const [groupFilter, setGroupFilter] = useState("");
  const assignableGroups = useMemo(
    () => groups.filter((group) => group.name !== "demo"),
    [groups],
  );
  useEffect(() => {
    if (
      groupFilter
      && groupFilter !== NO_GROUP_FILTER
      && !assignableGroups.some((group) => group.name === groupFilter)
    ) {
      setGroupFilter("");
    }
  }, [groupFilter, assignableGroups]);
  const filteredUsers = users.filter((user) => {
    if (!matchesSearch(user.username, query)) return false;
    if (roleFilter && user.role !== roleFilter) return false;
    if (groupFilter === NO_GROUP_FILTER && user.usergroup) return false;
    if (groupFilter && groupFilter !== NO_GROUP_FILTER && user.usergroup !== groupFilter) {
      return false;
    }
    return true;
  });

  return (
    <>
      <div className="management-panel-heading">
        <div>
          <h2>Users</h2>
          <p>Provision accounts; users set their password through Sign up.</p>
        </div>
        <span className="count-badge">{users.length}</span>
      </div>
      <form className="management-create-form user-create-form" onSubmit={onCreate}>
        <label className="sr-only" htmlFor="new-username">Username</label>
        <input
          id="new-username"
          maxLength={128}
          onChange={(event) => onUsernameChange(event.target.value)}
          pattern="[A-Za-z0-9][A-Za-z0-9_.-]{0,127}"
          placeholder="Username"
          required
          value={newUsername}
        />
        <label className="sr-only" htmlFor="new-user-role">Role</label>
        <select
          id="new-user-role"
          onChange={(event) => onRoleChange(event.target.value as User["role"])}
          value={newRole}
        >
          <option value="viewer">Viewer</option>
          <option value="admin">Admin</option>
        </select>
        <GroupSelect
          id="new-user-group"
          groups={assignableGroups}
          onChange={onUserGroupChange}
          value={newUserGroup}
        />
        <button className="primary-button" disabled={busy} type="submit">
          <Users size={15} /> Add user
        </button>
      </form>
      <div className="management-filters">
        <label className="sr-only" htmlFor="user-search">Search users</label>
        <input
          id="user-search"
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Search usernames"
          type="search"
          value={query}
        />
        <label className="sr-only" htmlFor="user-role-filter">Filter users by role</label>
        <select
          id="user-role-filter"
          onChange={(event) => setRoleFilter(event.target.value)}
          value={roleFilter}
        >
          <option value="">All roles</option>
          <option value="admin">Admin</option>
          <option value="viewer">Viewer</option>
        </select>
        <label className="sr-only" htmlFor="user-group-filter">Filter users by group</label>
        <select
          id="user-group-filter"
          onChange={(event) => setGroupFilter(event.target.value)}
          value={groupFilter}
        >
          <option value="">All groups</option>
          <option value={NO_GROUP_FILTER}>No group</option>
          {assignableGroups.map((group) => (
            <option key={group.name} value={group.name}>{group.name}</option>
          ))}
        </select>
        <p className="management-results-count">
          Showing {filteredUsers.length} of {users.length}
        </p>
      </div>
      <div className="management-list">
        {filteredUsers.map((user) => (
          <ManagedUserRow
            busy={busy}
            currentUser={user.username === currentUsername}
            groups={assignableGroups}
            key={user.username}
            onDelete={() => onDelete(user.username)}
            onSave={(role, usergroup) => onSave(user.username, role, usergroup)}
            user={user}
          />
        ))}
        {!filteredUsers.length && (
          <p className="management-empty">
            {users.length ? "No users match these filters." : "No users have been provisioned."}
          </p>
        )}
      </div>
    </>
  );
}

function ManagedUserRow({
  busy,
  currentUser,
  groups,
  onDelete,
  onSave,
  user,
}: {
  busy: boolean;
  currentUser: boolean;
  groups: ManagedGroup[];
  onDelete: () => void;
  onSave: (role: User["role"], usergroup: string) => void;
  user: ManagedUser;
}) {
  const [role, setRole] = useState<User["role"]>(user.role);
  const [usergroup, setUsergroup] = useState(user.usergroup);
  useEffect(() => {
    setRole(user.role);
    setUsergroup(user.usergroup);
  }, [user.role, user.usergroup]);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    onSave(role, usergroup);
  }

  return (
    <article className="management-card user-card">
      <div className="management-card-main">
        <div className="management-card-icon"><Shield size={17} /></div>
        <div className="managed-user-info">
          <h3>{user.username}{currentUser ? " (you)" : ""}</h3>
          <p>{user.password_set ? "Account active" : "Awaiting sign-up"}</p>
        </div>
      </div>
      <form className="managed-user-controls" onSubmit={submit}>
        <label>
          <span className="sr-only">Role for {user.username}</span>
          <select
            disabled={busy || currentUser}
            onChange={(event) => setRole(event.target.value as User["role"])}
            value={role}
          >
            <option value="viewer">Viewer</option>
            <option value="admin">Admin</option>
          </select>
        </label>
        <GroupSelect
          groups={groups}
          onChange={setUsergroup}
          value={usergroup}
        />
        <button className="secondary-button compact-button" disabled={busy} type="submit">
          Save
        </button>
        <button
          aria-label={`Remove user ${user.username}`}
          className="management-icon-button danger"
          disabled={busy || currentUser}
          onClick={onDelete}
          title={currentUser ? "You cannot remove your own account" : "Remove user"}
          type="button"
        >
          <Trash2 size={15} />
        </button>
      </form>
    </article>
  );
}

function GroupSelect({
  groups,
  id,
  onChange,
  value,
}: {
  groups: ManagedGroup[];
  id?: string;
  onChange: (group: string) => void;
  value: string;
}) {
  return (
    <select
      aria-label="User group"
      id={id}
      onChange={(event) => onChange(event.target.value)}
      value={value}
    >
      <option value="">No group</option>
      {groups.map((group) => (
        <option key={group.name} value={group.name}>{group.name}</option>
      ))}
    </select>
  );
}

function ModelsPanel({
  busy,
  groups,
  models,
  onDelete,
  onUpload,
  uploadFile,
  onUploadFileChange,
  onLink,
  onUnlink,
}: {
  busy: boolean;
  groups: ManagedGroup[];
  models: ManagedModel[];
  onDelete: (model: ManagedModel) => void;
  onUpload: (event: FormEvent<HTMLFormElement>) => void;
  uploadFile: File | null;
  onUploadFileChange: (file: File | null) => void;
  onLink: (group: string, model: string) => void;
  onUnlink: (group: string, model: string) => void;
}) {
  const uploadForm = useRef<HTMLFormElement>(null);
  const [query, setQuery] = useState("");
  const [groupFilter, setGroupFilter] = useState("");
  useEffect(() => {
    if (
      groupFilter
      && groupFilter !== UNLINKED_MODELS_FILTER
      && !groups.some((group) => group.name === groupFilter)
    ) {
      setGroupFilter("");
    }
  }, [groupFilter, groups]);
  useEffect(() => {
    if (!uploadFile) uploadForm.current?.reset();
  }, [uploadFile]);
  const filteredModels = models.filter((model) => {
    if (!matchesSearch(model.name, query)) return false;
    if (groupFilter === UNLINKED_MODELS_FILTER) return model.groups.length === 0;
    return !groupFilter || model.groups.includes(groupFilter);
  });

  return (
    <>
      <div className="management-panel-heading">
        <div>
          <h2>Models</h2>
          <p>Upload shared GLB assets and assign them to the groups that can use them.</p>
        </div>
        <span className="count-badge">{models.length}</span>
      </div>
      <form
        className="management-create-form upload-model-form"
        onSubmit={onUpload}
        ref={uploadForm}
      >
        <label className="model-file-picker">
          <Upload size={15} />
          <span>{uploadFile?.name ?? "Choose a .glb model"}</span>
          <input
            accept=".glb,model/gltf-binary"
            onChange={(event) => onUploadFileChange(event.target.files?.[0] ?? null)}
            type="file"
          />
        </label>
        <button className="primary-button" disabled={busy || !uploadFile} type="submit">
          <Upload size={15} /> Upload model
        </button>
      </form>
      <div className="management-filters">
        <label className="sr-only" htmlFor="model-search">Search models</label>
        <input
          id="model-search"
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Search model filenames"
          type="search"
          value={query}
        />
        <label className="sr-only" htmlFor="model-group-filter">Filter models by group</label>
        <select
          id="model-group-filter"
          onChange={(event) => setGroupFilter(event.target.value)}
          value={groupFilter}
        >
          <option value="">All groups</option>
          <option value={UNLINKED_MODELS_FILTER}>Not assigned</option>
          {groups.map((group) => (
            <option key={group.name} value={group.name}>{group.name}</option>
          ))}
        </select>
        <p className="management-results-count">
          Showing {filteredModels.length} of {models.length}
        </p>
      </div>
      <div className="management-list">
        {filteredModels.map((model) => (
          <ManagedModelRow
            busy={busy}
            groups={groups}
            key={model.name}
            model={model}
            onDelete={() => onDelete(model)}
            onLink={(group) => onLink(group, model.name)}
            onUnlink={(group) => onUnlink(group, model.name)}
          />
        ))}
        {!filteredModels.length && (
          <p className="management-empty">
            {models.length ? "No models match these filters." : "No models have been uploaded."}
          </p>
        )}
      </div>
    </>
  );
}

function ManagedModelRow({
  busy,
  groups,
  model,
  onDelete,
  onLink,
  onUnlink,
}: {
  busy: boolean;
  groups: ManagedGroup[];
  model: ManagedModel;
  onDelete: () => void;
  onLink: (group: string) => void;
  onUnlink: (group: string) => void;
}) {
  const [selectedGroup, setSelectedGroup] = useState("");
  const availableGroups = groups.filter((group) => !model.groups.includes(group.name));

  return (
    <article className="management-card model-card">
      <div className="management-card-main">
        <div className="management-card-icon"><Box size={17} /></div>
        <div className="managed-model-info">
          <h3>{model.name}</h3>
          <p>{model.groups.length ? `Assigned to ${model.groups.length} group(s)` : "Not assigned to any group"}</p>
          <div className="model-group-links">
            {model.groups.map((group) => (
              <span className="model-group-chip" key={group}>
                {group}
                <button
                  aria-label={`Remove ${model.name} from ${group}`}
                  disabled={busy}
                  onClick={() => onUnlink(group)}
                  title={`Remove from ${group}`}
                  type="button"
                >
                  <Unlink size={12} />
                </button>
              </span>
            ))}
          </div>
        </div>
      </div>
      <div className="managed-model-actions">
        <select
          aria-label={`Select group for ${model.name}`}
          disabled={busy || !availableGroups.length}
          onChange={(event) => setSelectedGroup(event.target.value)}
          value={selectedGroup}
        >
          <option value="">Assign to group</option>
          {availableGroups.map((group) => (
            <option key={group.name} value={group.name}>{group.name}</option>
          ))}
        </select>
        <button
          className="secondary-button compact-button"
          disabled={busy || !selectedGroup}
          onClick={() => {
            onLink(selectedGroup);
            setSelectedGroup("");
          }}
          type="button"
        >
          <Link2 size={13} /> Assign
        </button>
        <button
          aria-label={`Delete model ${model.name}`}
          className="management-icon-button danger"
          disabled={busy}
          onClick={onDelete}
          title="Delete model and remove all group assignments"
          type="button"
        >
          <Trash2 size={15} />
        </button>
      </div>
    </article>
  );
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong. Please try again.";
}
