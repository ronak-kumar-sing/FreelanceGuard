// cn(): join class names (clsx) and let a later Tailwind class win over a conflicting one (tailwind-merge).
import { type ClassValue, clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}
