"use client";

/**
 * Prototype authentication.
 *
 * Accounts live in localStorage. This is NOT secure and is only for the demo.
 * The AuthProvider exposes the same interface a real provider (OIDC/SAML via
 * FastAPI, NextAuth, Keycloak for private deployments) would: login, logout,
 * register, requestPasswordReset, updateProfile — swap the implementation only.
 */
import * as React from "react";
import type { Role } from "./roles";

export interface User {
  id: string;
  name: string;
  email: string;
  role: Role | "pending";
  title?: string;
  organization: string;
  phone?: string;
  created_at: string;
  status: "active" | "pending_approval" | "disabled";
}

export const DEMO_PASSWORD = "demo1234";

export const SEED_USERS: User[] = [
  { id: "u-pm", name: "Arjun Rao", email: "procurement@kaya.demo", role: "procurement_manager", title: "Head of Procurement", organization: "Demo Infra Projects (synthetic)", created_at: "2026-08-01T09:00:00Z", status: "active" },
  { id: "u-proj", name: "Rohan Iyer", email: "projects@kaya.demo", role: "project_manager", title: "Project Manager, Hinjewadi DC", organization: "Demo Infra Projects (synthetic)", created_at: "2026-08-03T09:00:00Z", status: "active" },
  { id: "u-site", name: "Kavya Nair", email: "site@kaya.demo", role: "site_engineer", title: "Site Electrical Engineer", organization: "Demo Infra Projects (synthetic)", created_at: "2026-08-05T09:00:00Z", status: "active" },
  { id: "u-admin", name: "Meera Kapoor", email: "admin@kaya.demo", role: "admin", title: "IT & Systems Lead", organization: "Demo Infra Projects (synthetic)", created_at: "2026-08-01T09:00:00Z", status: "active" },
];

interface StoredUser extends User {
  password: string;
}

const USERS_KEY = "kaya.users.v1";
const SESSION_KEY = "kaya.session.v1";

function loadUsers(): StoredUser[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = localStorage.getItem(USERS_KEY);
    if (raw) return JSON.parse(raw);
  } catch {}
  const seeded = SEED_USERS.map((u) => ({ ...u, password: DEMO_PASSWORD }));
  localStorage.setItem(USERS_KEY, JSON.stringify(seeded));
  return seeded;
}

function saveUsers(u: StoredUser[]) {
  localStorage.setItem(USERS_KEY, JSON.stringify(u));
}

interface AuthCtx {
  user: User | null;
  ready: boolean;
  users: User[];
  login: (email: string, password: string) => Promise<User>;
  logout: () => void;
  register: (u: { name: string; email: string; password: string; organization: string }) => Promise<User>;
  requestPasswordReset: (email: string) => Promise<void>;
  updateProfile: (patch: Partial<Pick<User, "name" | "title" | "phone" | "organization">>) => void;
  changePassword: (current: string, next: string) => Promise<void>;
  adminUpdateUser: (id: string, patch: Partial<Pick<User, "role" | "status">>) => void;
  adminCreateUser: (u: { name: string; email: string; role: Role; organization: string }) => User;
}

const Ctx = React.createContext<AuthCtx | null>(null);

// eslint-disable-next-line @typescript-eslint/no-unused-vars
const strip = ({ password: _p, ...u }: StoredUser): User => u;

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [users, setUsers] = React.useState<StoredUser[]>([]);
  const [user, setUser] = React.useState<User | null>(null);
  const [ready, setReady] = React.useState(false);

  React.useEffect(() => {
    const all = loadUsers();
    setUsers(all);
    const sid = localStorage.getItem(SESSION_KEY);
    const u = all.find((x) => x.id === sid && x.status === "active");
    if (u) setUser(strip(u));
    setReady(true);
  }, []);

  const persist = (next: StoredUser[]) => {
    setUsers(next);
    saveUsers(next);
  };

  const value: AuthCtx = {
    user,
    ready,
    users: users.map(strip),
    async login(email, password) {
      await new Promise((r) => setTimeout(r, 350));
      const u = users.find((x) => x.email.toLowerCase() === email.trim().toLowerCase());
      if (!u || u.password !== password) throw new Error("Incorrect email or password.");
      if (u.status === "pending_approval")
        throw new Error("Your account is awaiting role assignment by a System Administrator.");
      if (u.status === "disabled") throw new Error("This account has been disabled.");
      localStorage.setItem(SESSION_KEY, u.id);
      setUser(strip(u));
      return strip(u);
    },
    logout() {
      localStorage.removeItem(SESSION_KEY);
      setUser(null);
    },
    async register({ name, email, password, organization }) {
      await new Promise((r) => setTimeout(r, 400));
      if (users.some((x) => x.email.toLowerCase() === email.toLowerCase()))
        throw new Error("An account with this email already exists.");
      // Internal sign-ups never self-assign a role: an administrator must approve them.
      const nu: StoredUser = {
        id: `u-${Date.now().toString(36)}`,
        name,
        email,
        password,
        organization,
        role: "pending",
        status: "pending_approval",
        created_at: new Date().toISOString(),
      };
      persist([...users, nu]);
      return strip(nu);
    },
    async requestPasswordReset() {
      await new Promise((r) => setTimeout(r, 400));
      // Prototype: no email is sent. A real deployment would call the identity provider.
    },
    updateProfile(patch) {
      if (!user) return;
      const next = users.map((u) => (u.id === user.id ? { ...u, ...patch } : u));
      persist(next);
      setUser({ ...user, ...patch });
    },
    async changePassword(current, nextPw) {
      const u = users.find((x) => x.id === user?.id);
      if (!u || u.password !== current) throw new Error("Current password is incorrect.");
      if (nextPw.length < 8) throw new Error("New password must be at least 8 characters.");
      persist(users.map((x) => (x.id === u.id ? { ...x, password: nextPw } : x)));
    },
    adminUpdateUser(id, patch) {
      persist(
        users.map((u) =>
          u.id === id
            ? { ...u, ...patch, status: patch.status ?? (patch.role && u.status === "pending_approval" ? "active" : u.status) }
            : u,
        ),
      );
    },
    adminCreateUser({ name, email, role, organization }) {
      const nu: StoredUser = {
        id: `u-${Date.now().toString(36)}`,
        name, email, role, organization,
        password: DEMO_PASSWORD,
        status: "active",
        created_at: new Date().toISOString(),
      };
      persist([...users, nu]);
      return strip(nu);
    },
  };

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth() {
  const c = React.useContext(Ctx);
  if (!c) throw new Error("useAuth outside AuthProvider");
  return c;
}
