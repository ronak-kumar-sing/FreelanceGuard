export interface DemoUser {
  id: string;
  name: string;
  roleLabel: string;
}

export const DEMO_USERS: DemoUser[] = [
  {
    id: "00000000-0000-0000-0000-000000000001",
    name: "Asha",
    roleLabel: "Client",
  },
  {
    id: "00000000-0000-0000-0000-000000000002",
    name: "Kenji",
    roleLabel: "Freelancer",
  },
  {
    id: "00000000-0000-0000-0000-000000000003",
    name: "Admin",
    roleLabel: "Admin",
  },
];
