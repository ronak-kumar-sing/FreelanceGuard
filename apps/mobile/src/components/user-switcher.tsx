import React from "react";
import { Pressable, View, useWindowDimensions } from "react-native";
import { useRouter } from "expo-router";
import { Avatar, AvatarFallback } from "@/components/reusables/avatar";
import { Text as UIText } from "@/components/reusables/text";
import { Icon } from "@/components/icon";
import { formatDemoUserLabel, shortDemoName } from "@/lib/demo-users";
import { useSession } from "@/lib/session";
import { cn } from "@/lib/utils";
import { colors } from "@/lib/theme";

export function UserSwitcher() {
  const { user, config, demoLogin, logout } = useSession();
  const router = useRouter();
  const { width } = useWindowDimensions();
  const isNarrow = width < 500;

  if (!user) {
    return null;
  }

  const demoUsers = config?.demo_users ?? [];
  const showDemoPills = Boolean(config?.demo_login) && demoUsers.length > 0;
  const isInvitedCandidate =
    user.roleLabel === "Invited freelancer" &&
    !demoUsers.some((seeded) => seeded.id === user.id);
  const initial = (user.name.trim()[0] ?? "?").toUpperCase();
  const shortName = shortDemoName(user.name, user.roleLabel);

  return (
    <View className="w-full bg-card border-b border-border py-1 gap-1">
      <View className="flex-row items-center justify-between gap-2 px-3 sm:px-4">
        <View className="flex-row items-center gap-1.5 flex-1 min-w-0">
          <Avatar alt={user.name} className="size-7">
            <AvatarFallback className="bg-accent">
              <UIText className="text-accent-foreground text-xs font-semibold">
                {initial}
              </UIText>
            </AvatarFallback>
          </Avatar>
          <UIText
            numberOfLines={1}
            className="text-xs text-muted-foreground font-medium shrink"
          >
            Signed in as {shortName}
          </UIText>
          <View className="px-2 py-0.5 rounded-full border border-border bg-muted shrink-0">
            <UIText className="text-[11px] font-medium text-foreground">
              {user.roleLabel}
            </UIText>
          </View>
        </View>
        <View className="flex-row items-center gap-1.5 shrink-0">
          {user.isAdmin ? (
            <Pressable
              onPress={() => {
                router.push("/admin-usage");
              }}
              hitSlop={6}
              accessibilityRole="button"
              className="px-2 py-0.5 rounded-full border border-primary/20 bg-accent active:bg-accent/80 shrink-0"
            >
              <UIText className="text-xs font-semibold text-accent-foreground">
                AI usage
              </UIText>
            </Pressable>
          ) : null}
          <Pressable
            onPress={() => {
              void logout();
            }}
            hitSlop={6}
            accessibilityRole="button"
            accessibilityLabel="Log out"
            className="px-2 py-0.5 rounded-lg border border-border bg-card active:bg-muted flex-row items-center gap-1 shrink-0"
          >
            <Icon name="logout" size={13} color={colors.foreground} />
            <UIText className="text-xs font-semibold text-foreground">
              Log out
            </UIText>
          </Pressable>
        </View>
      </View>

      {showDemoPills ? (
        <View className="flex-row flex-wrap items-center gap-1.5 px-3 sm:px-4">
          <UIText className="text-xs text-muted-foreground font-medium shrink-0">
            Demo login
          </UIText>
          {demoUsers.map((demoUser) => {
            const isActive = demoUser.id === user.id;
            const label = formatDemoUserLabel(
              demoUser.display_name,
              demoUser.role_label,
              isNarrow
            );

            return (
              <Pressable
                key={demoUser.id}
                onPress={() => {
                  void demoLogin(
                    demoUser.id,
                    demoUser.display_name,
                    demoUser.role_label
                  );
                }}
                hitSlop={4}
                accessibilityRole="button"
                accessibilityState={{ selected: isActive }}
                className={cn(
                  "px-2 py-0.5 rounded-full border flex-row items-center gap-1",
                  isActive
                    ? "bg-primary border-primary"
                    : "bg-card border-border active:bg-muted"
                )}
              >
                <UIText
                  className={cn(
                    "text-xs font-medium",
                    isActive ? "text-primary-foreground" : "text-foreground"
                  )}
                >
                  {label}
                </UIText>
              </Pressable>
            );
          })}

          {isInvitedCandidate ? (
            <View className="px-2 py-0.5 rounded-full border bg-warning border-warning flex-row items-center gap-1">
              <UIText className="text-xs font-medium text-warning-foreground">
                {formatDemoUserLabel(user.name, user.roleLabel, isNarrow)}
              </UIText>
              <Pressable
                hitSlop={8}
                accessibilityRole="button"
                accessibilityLabel={`Remove ${user.name}`}
                onPress={() => {
                  const fallback = demoUsers[0];
                  if (fallback) {
                    void demoLogin(
                      fallback.id,
                      fallback.display_name,
                      fallback.role_label
                    );
                  }
                }}
                className="pl-0.5"
              >
                <Icon name="close" size={12} color={colors.primaryForeground} />
              </Pressable>
            </View>
          ) : null}
        </View>
      ) : null}
    </View>
  );
}
