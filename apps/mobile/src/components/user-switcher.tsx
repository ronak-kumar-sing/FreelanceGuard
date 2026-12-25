import React, { useState } from "react";
import {
  Modal,
  Pressable,
  ScrollView,
  View,
  useWindowDimensions,
} from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { useRouter } from "expo-router";
import { Text } from "@/components/reusables/text";
import { Icon } from "@/components/icon";
import {
  Avatar,
  AvatarFallback,
  Button,
  IconButton,
  ListGroup,
  ListRow,
  SectionTitle,
} from "@/components/ui";
import { formatDemoUserLabel } from "@/lib/demo-users";
import { useSession } from "@/lib/session";
import { colors } from "@/lib/theme";

export function AccountButton() {
  const { user, config, demoLogin, logout } = useSession();
  const router = useRouter();
  const { width } = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const [open, setOpen] = useState(false);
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

  return (
    <>
      <Pressable
        onPress={() => setOpen(true)}
        accessibilityRole="button"
        accessibilityLabel={`Account, signed in as ${user.name}`}
        className="h-11 w-11 rounded-full bg-accent border border-border items-center justify-center active:bg-muted"
      >
        <Text className="text-sm font-bold text-primary">{initial}</Text>
      </Pressable>

      <Modal
        transparent
        animationType="slide"
        visible={open}
        onRequestClose={() => setOpen(false)}
      >
        <View className="flex-1 justify-end">
          <Pressable
            onPress={() => setOpen(false)}
            accessibilityRole="button"
            accessibilityLabel="Close account menu"
            className="absolute inset-0 bg-foreground/40"
          />
          <View className="bg-card rounded-t-3xl border-t border-x border-border w-full max-w-[480px] max-h-[85%] self-center overflow-hidden">
            <ScrollView
              bounces={false}
              contentContainerStyle={{
                paddingBottom: Math.max(insets.bottom, 20),
              }}
              contentContainerClassName="px-5 pt-5 gap-5"
            >
              <View className="flex-row items-center justify-between gap-3">
                <View className="flex-row items-center gap-3 flex-1 min-w-0">
                  <Avatar alt={user.name} className="size-10">
                    <AvatarFallback className="bg-accent">
                      <Text className="text-sm font-bold text-primary">
                        {initial}
                      </Text>
                    </AvatarFallback>
                  </Avatar>
                  <View className="flex-1 min-w-0 gap-0.5">
                    <Text
                      numberOfLines={1}
                      className="text-base font-semibold text-foreground"
                    >
                      {user.name}
                    </Text>
                    <Text
                      numberOfLines={1}
                      className="text-xs text-muted-foreground"
                    >
                      {user.roleLabel}
                    </Text>
                  </View>
                </View>
                <IconButton
                  icon="close"
                  label="Close"
                  onPress={() => setOpen(false)}
                />
              </View>

              {showDemoPills ? (
                <View className="gap-2.5">
                  <SectionTitle title="Switch demo account" />
                  <ListGroup>
                    {demoUsers.map((demoUser) => {
                      const isActive = demoUser.id === user.id;
                      const label = formatDemoUserLabel(
                        demoUser.display_name,
                        demoUser.role_label,
                        isNarrow
                      );

                      return (
                        <ListRow
                          key={demoUser.id}
                          title={label}
                          accessibilityLabel={
                            isActive ? `${label}, current account` : label
                          }
                          right={
                            isActive ? (
                              <Icon
                                name="check"
                                size={18}
                                color={colors.primary}
                              />
                            ) : undefined
                          }
                          onPress={() => {
                            setOpen(false);
                            void demoLogin(
                              demoUser.id,
                              demoUser.display_name,
                              demoUser.role_label
                            );
                          }}
                        />
                      );
                    })}

                    {isInvitedCandidate ? (
                      <ListRow
                        title={formatDemoUserLabel(
                          user.name,
                          user.roleLabel,
                          isNarrow
                        )}
                        left={
                          <Icon
                            name="invite_person"
                            size={18}
                            color={colors.warning}
                          />
                        }
                        right={
                          <Pressable
                            onPress={() => {
                              setOpen(false);
                              const fallback = demoUsers[0];
                              if (fallback) {
                                void demoLogin(
                                  fallback.id,
                                  fallback.display_name,
                                  fallback.role_label
                                );
                              }
                            }}
                            accessibilityRole="button"
                            accessibilityLabel={`Remove ${user.name}`}
                            className="h-11 w-11 rounded-full items-center justify-center active:bg-muted"
                          >
                            <Icon
                              name="close"
                              size={18}
                              color={colors.mutedForeground}
                            />
                          </Pressable>
                        }
                      />
                    ) : null}
                  </ListGroup>
                </View>
              ) : null}

              {user.isAdmin ? (
                <ListGroup>
                  <ListRow
                    title="AI usage"
                    left={<Icon name="ai" size={18} color={colors.primary} />}
                    onPress={() => {
                      setOpen(false);
                      router.push("/admin-usage");
                    }}
                  />
                </ListGroup>
              ) : null}

              <Button
                variant="secondary"
                icon="logout"
                title="Log out"
                accessibilityLabel="Log out"
                onPress={() => {
                  setOpen(false);
                  void logout();
                }}
              />
            </ScrollView>
          </View>
        </View>
      </Modal>
    </>
  );
}
