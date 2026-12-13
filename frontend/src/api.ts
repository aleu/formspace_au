export interface User {
  username: string;
  role: "admin" | "viewer";
  usergroup: string;
}

export interface ManagedUser extends User {
  password_set: boolean;
}

export interface ManagedGroup {
  name: string;
  assigned_users: string[];
}

export interface ModelFile {
  name: string;
}

export interface ManagedModel extends ModelFile {
  groups: string[];
}

const API_BASE = import.meta.env.VITE_API_BASE ?? "";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (!(init?.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    credentials: "include",
    headers,
  });
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string") {
        message = body.detail;
      } else if (
        typeof body.detail === "object" &&
        body.detail !== null &&
        "message" in body.detail &&
        typeof body.detail.message === "string"
      ) {
        message = body.detail.message;
      }
    } catch (error) {
      if (!(error instanceof SyntaxError)) throw error;
    }
    throw new ApiError(message, response.status);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  me: () => request<User>("/api/auth/me"),
  login: (username: string, password: string) =>
    request<User>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),
  signup: (username: string, password: string, confirmPassword: string) =>
    request<User>("/api/auth/signup", {
      method: "POST",
      body: JSON.stringify({
        username,
        password,
        confirm_password: confirmPassword,
      }),
    }),
  logout: () => request<void>("/api/auth/logout", { method: "POST" }),
  models: () => request<ModelFile[]>("/api/models"),
  modelUrl: (name: string) =>
    `${API_BASE}/api/models/${encodeURIComponent(name)}`,
  adminGroups: () => request<ManagedGroup[]>("/api/admin/groups"),
  createGroup: (name: string) =>
    request<ManagedGroup>("/api/admin/groups", {
      method: "POST",
      body: JSON.stringify({ name }),
    }),
  deleteGroup: (name: string) =>
    request<void>(`/api/admin/groups/${encodeURIComponent(name)}`, {
      method: "DELETE",
    }),
  adminUsers: () => request<ManagedUser[]>("/api/admin/users"),
  createUser: (username: string, role: User["role"], usergroup: string) =>
    request<ManagedUser>("/api/admin/users", {
      method: "POST",
      body: JSON.stringify({ username, role, usergroup }),
    }),
  updateUser: (username: string, role: User["role"], usergroup: string) =>
    request<ManagedUser>(`/api/admin/users/${encodeURIComponent(username)}`, {
      method: "PUT",
      body: JSON.stringify({ role, usergroup }),
    }),
  deleteUser: (username: string) =>
    request<void>(`/api/admin/users/${encodeURIComponent(username)}`, {
      method: "DELETE",
    }),
  adminModels: () => request<ManagedModel[]>("/api/admin/models"),
  uploadModel: (file: File) => {
    const formData = new FormData();
    formData.append("file", file);
    return request<ManagedModel>("/api/admin/models", {
      method: "POST",
      body: formData,
    });
  },
  deleteModel: (name: string) =>
    request<void>(`/api/admin/models/${encodeURIComponent(name)}`, {
      method: "DELETE",
    }),
  linkModel: (group: string, model: string) =>
    request<void>(
      `/api/admin/groups/${encodeURIComponent(group)}/models/${encodeURIComponent(model)}`,
      { method: "PUT" },
    ),
  unlinkModel: (group: string, model: string) =>
    request<void>(
      `/api/admin/groups/${encodeURIComponent(group)}/models/${encodeURIComponent(model)}`,
      { method: "DELETE" },
    ),
};
