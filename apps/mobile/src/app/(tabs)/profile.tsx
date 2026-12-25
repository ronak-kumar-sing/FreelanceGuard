import React, { useCallback, useState } from "react";
import { ActivityIndicator, Pressable, View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { Text } from "@/components/reusables/text";
import {
  Badge,
  Button,
  Card,
  ErrorBox,
  H1,
  IconButton,
  Input,
  Label,
  Loading,
  Muted,
  Screen,
  SectionTitle,
  Switch,
  Textarea,
} from "@/components/ui";
import { Icon } from "@/components/icon";
import { useSession } from "@/lib/session";
import { api, ApiError } from "@/lib/api";
import { Currency, ProfileIn, ProfileOut } from "@/lib/types";
import {
  formatDate,
  formatMoney,
  fromMinorUnits,
  toMinorUnits,
} from "@/lib/format";
import { SKILLS } from "@/lib/skills";
import { cn } from "@/lib/utils";
import { colors } from "@/lib/theme";

interface ProfileFormErrors {
  headline?: string;
  skills?: string;
  languages?: string;
  rateMin?: string;
  rateMax?: string;
  availableFrom?: string;
  hoursPerWeek?: string;
  bio?: string;
}

const CURRENCIES: readonly Currency[] = ["INR", "JPY"];

function isValidIsoDate(value: string): boolean {
  const match = value.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (!match) return false;
  const year = parseInt(match[1], 10);
  const month = parseInt(match[2], 10);
  const day = parseInt(match[3], 10);
  if (month < 1 || month > 12 || day < 1 || day > 31) return false;
  const date = new Date(Date.UTC(year, month - 1, day));
  return (
    date.getUTCFullYear() === year &&
    date.getUTCMonth() === month - 1 &&
    date.getUTCDate() === day
  );
}

function parseLanguages(value: string): string[] {
  return value
    .split(",")
    .map((s) => s.trim())
    .filter((s) => s.length > 0);
}

// Forward web aria-invalid while keeping TextInputProps strict in React Native 0.88 types.
function ariaInvalid(
  hasError: boolean
): Partial<React.ComponentProps<typeof Input>> {
  return (hasError
    ? { "aria-invalid": true }
    : {}) as unknown as Partial<React.ComponentProps<typeof Input>>;
}

export default function ProfileScreen() {
  const router = useRouter();
  const { user } = useSession();
  const userId = user?.id;

  const [profile, setProfile] = useState<ProfileOut | null>(null);
  const [hasLoaded, setHasLoaded] = useState<boolean>(false);
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [headline, setHeadline] = useState<string>("");
  const [selectedSkills, setSelectedSkills] = useState<string[]>([]);
  const [languagesText, setLanguagesText] = useState<string>("");
  const [currency, setCurrency] = useState<Currency>("INR");
  const [rateMinText, setRateMinText] = useState<string>("");
  const [rateMaxText, setRateMaxText] = useState<string>("");
  const [availableFrom, setAvailableFrom] = useState<string>("");
  const [hoursPerWeekText, setHoursPerWeekText] = useState<string>("");
  const [bio, setBio] = useState<string>("");
  const [openToRescue, setOpenToRescue] = useState<boolean>(false);

  const [fieldErrors, setFieldErrors] = useState<ProfileFormErrors>({});
  const [saving, setSaving] = useState<boolean>(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saveNeedsVerify, setSaveNeedsVerify] = useState<boolean>(false);
  const [savedAt, setSavedAt] = useState<string | null>(null);

  const applyProfileToForm = useCallback((data: ProfileOut | null) => {
    if (!data) {
      setHeadline("");
      setSelectedSkills([]);
      setLanguagesText("");
      setCurrency("INR");
      setRateMinText("");
      setRateMaxText("");
      setAvailableFrom("");
      setHoursPerWeekText("");
      setBio("");
      setOpenToRescue(false);
      return;
    }

    setHeadline(data.headline ?? "");
    setSelectedSkills(Array.isArray(data.skills) ? data.skills : []);
    setLanguagesText(
      Array.isArray(data.languages) ? data.languages.join(", ") : ""
    );
    setCurrency(data.currency);
    setRateMinText(fromMinorUnits(data.rate_min, data.currency));
    setRateMaxText(fromMinorUnits(data.rate_max, data.currency));
    setAvailableFrom(data.available_from ?? "");
    setHoursPerWeekText(String(data.hours_per_week));
    setBio(data.bio ?? "");
    setOpenToRescue(Boolean(data.open_to_rescue));
  }, []);

  const fetchProfile = useCallback(
    async (isRefresh = false) => {
      if (!userId) return;
      if (isRefresh) {
        setRefreshing(true);
      } else {
        setLoading(true);
        setHasLoaded(false);
      }
      setLoadError(null);
      setFieldErrors({});
      setSaveError(null);
      setSaveNeedsVerify(false);
      setSavedAt(null);

      try {
        const data = await api<ProfileOut>("/me/profile");
        setProfile(data);
        applyProfileToForm(data);
        setHasLoaded(true);
      } catch (err: unknown) {
        if (err instanceof ApiError && err.status === 404) {
          setProfile(null);
          applyProfileToForm(null);
          setHasLoaded(true);
        } else if (err instanceof ApiError) {
          setLoadError(err.message);
        } else if (err instanceof Error) {
          setLoadError(err.message);
        } else {
          setLoadError("Failed to load profile.");
        }
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [userId, applyProfileToForm]
  );

  useFocusEffect(
    useCallback(() => {
      fetchProfile();
    }, [fetchProfile])
  );

  if (!user) {
    return null;
  }

  const clearFieldError = (field: keyof ProfileFormErrors) => {
    setFieldErrors((prev) => {
      if (!prev[field]) return prev;
      const next = { ...prev };
      delete next[field];
      return next;
    });
  };

  const handleToggleSkill = (skill: string) => {
    if (selectedSkills.includes(skill)) {
      setSelectedSkills((prev) => prev.filter((s) => s !== skill));
      clearFieldError("skills");
      return;
    }
    if (selectedSkills.length >= 10) {
      setFieldErrors((prev) => ({
        ...prev,
        skills: "Select at most 10 skills.",
      }));
      return;
    }
    setSelectedSkills((prev) => [...prev, skill]);
    clearFieldError("skills");
  };

  const handleSave = async () => {
    if (saving) return;

    const errors: ProfileFormErrors = {};
    const trimmedHeadline = headline.trim();
    if (trimmedHeadline.length < 1 || trimmedHeadline.length > 120) {
      errors.headline = "Headline must be 1 to 120 characters.";
    }

    if (selectedSkills.length < 1 || selectedSkills.length > 10) {
      errors.skills = "Select 1 to 10 skills.";
    }

    const languages = parseLanguages(languagesText);
    if (languages.length < 1 || languages.length > 5) {
      errors.languages = "Enter 1 to 5 languages, separated by commas.";
    }

    const rateMinMinor = toMinorUnits(rateMinText, currency);
    if (rateMinMinor === null || rateMinMinor <= 0) {
      errors.rateMin =
        currency === "INR"
          ? "Enter a minimum rate greater than 0 in rupees."
          : "Enter a minimum rate greater than 0 in whole yen.";
    }

    const rateMaxMinor = toMinorUnits(rateMaxText, currency);
    if (rateMaxMinor === null || rateMaxMinor <= 0) {
      errors.rateMax =
        currency === "INR"
          ? "Enter a maximum rate greater than 0 in rupees."
          : "Enter a maximum rate greater than 0 in whole yen.";
    } else if (rateMinMinor !== null && rateMaxMinor < rateMinMinor) {
      errors.rateMax = "Maximum rate must be at least the minimum rate.";
    }

    const trimmedAvailableFrom = availableFrom.trim();
    if (!isValidIsoDate(trimmedAvailableFrom)) {
      errors.availableFrom = "Enter a valid date as YYYY-MM-DD.";
    }

    const hoursTrimmed = hoursPerWeekText.trim();
    const parsedHours = /^\d+$/.test(hoursTrimmed)
      ? parseInt(hoursTrimmed, 10)
      : NaN;
    if (isNaN(parsedHours) || parsedHours < 1 || parsedHours > 60) {
      errors.hoursPerWeek = "Enter a whole number from 1 to 60.";
    }

    if (bio.length > 1000) {
      errors.bio = "Bio must be 1000 characters or fewer.";
    }

    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors);
      setSaveError(null);
      setSavedAt(null);
      return;
    }

    setFieldErrors({});
    setSaveError(null);
    setSaveNeedsVerify(false);
    setSavedAt(null);
    setSaving(true);

    const trimmedBio = bio.trim();
    const payload: ProfileIn = {
      headline: trimmedHeadline,
      skills: selectedSkills,
      languages,
      currency,
      rate_min: rateMinMinor!,
      rate_max: rateMaxMinor!,
      available_from: trimmedAvailableFrom,
      hours_per_week: parsedHours,
      bio: trimmedBio.length > 0 ? trimmedBio : null,
      open_to_rescue: openToRescue,
    };

    try {
      const saved = await api<ProfileOut>("/me/profile", {
        method: "PUT",
        json: payload,
      });
      setProfile(saved);
      applyProfileToForm(saved);
      setHasLoaded(true);
      setSavedAt(saved.updated_at);
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setSaveError(err.message);
        setSaveNeedsVerify(
          err.status === 403 &&
            err.message.toLowerCase().includes("verify your email")
        );
      } else if (err instanceof Error) {
        setSaveError(err.message);
      } else {
        setSaveError("Failed to save profile.");
      }
    } finally {
      setSaving(false);
    }
  };

  const rateMinPreview = toMinorUnits(rateMinText, currency);
  const rateMaxPreview = toMinorUnits(rateMaxText, currency);
  const rateUnitHint =
    currency === "INR" ? "whole rupees" : "whole yen";

  return (
    <Screen>
      <View className="flex-row items-center justify-between mb-6 flex-wrap gap-3">
        <H1 className="flex-1 min-w-0">My profile</H1>
        <IconButton
          icon="refresh"
          label="Refresh"
          onPress={() => fetchProfile(true)}
          loading={refreshing}
          disabled={refreshing || saving}
          className="shrink-0"
        />
      </View>

      {loading && !hasLoaded ? (
        <Loading message="Loading profile..." />
      ) : loadError && !hasLoaded ? (
        <ErrorBox message={loadError} className="mb-4">
          <View className="flex-row">
            <Button
              variant="secondary"
              onPress={() => fetchProfile(true)}
              title="Try again"
            />
          </View>
        </ErrorBox>
      ) : (
        <View className="gap-6">
          {loadError && <ErrorBox message={loadError} />}

          {profile !== null && (
            <Card className="gap-3">
              <SectionTitle
                title="Trust"
                icon="verified"
                right={
                  profile.trust.status === "new" ? (
                    <Badge status="new" label="New freelancer" />
                  ) : undefined
                }
              />

              {profile.trust.status === "new" && (
                <Text className="text-sm text-muted-foreground">
                  Fewer than two completed milestones, so no score yet.
                </Text>
              )}

              <View className="flex-row flex-wrap gap-4 pt-3 border-t border-border">
                <View className="min-w-[110px] flex-1">
                  <Muted className="text-xs">Completed milestones</Muted>
                  <Text
                    className="text-base font-bold text-foreground mt-0.5"
                    style={{ fontVariant: ["tabular-nums"] }}
                  >
                    {profile.trust.completed_milestones}
                  </Text>
                </View>
                <View className="min-w-[110px] flex-1">
                  <Muted className="text-xs">On time</Muted>
                  <Text
                    className="text-base font-bold text-foreground mt-0.5"
                    style={{ fontVariant: ["tabular-nums"] }}
                  >
                    {profile.trust.on_time_percent !== null
                      ? `${profile.trust.on_time_percent}%`
                      : "—"}
                  </Text>
                </View>
                <View className="min-w-[110px] flex-1">
                  <Muted className="text-xs">Deals abandoned</Muted>
                  <Text
                    className="text-base font-bold text-foreground mt-0.5"
                    style={{ fontVariant: ["tabular-nums"] }}
                  >
                    {profile.trust.deals_abandoned}
                  </Text>
                </View>
              </View>
            </Card>
          )}

          <Card className="gap-4">
            <SectionTitle
              title={
                profile === null
                  ? "Create your freelancer profile"
                  : "Profile details"
              }
            />

            {/* Headline */}
            <View className="gap-1.5">
              <View className="flex-row items-center justify-between gap-2">
                <Label nativeID="profile-headline-label">Headline</Label>
                <Text className="text-xs text-muted-foreground shrink-0">
                  {headline.trim().length}/120
                </Text>
              </View>
              <Input
                aria-labelledby="profile-headline-label"
                value={headline}
                onChangeText={(val) => {
                  setHeadline(val);
                  clearFieldError("headline");
                }}
                placeholder="e.g. Full-stack React Native and FastAPI developer"
                editable={!saving}
                className={cn(
                  "h-12 sm:h-12 rounded-xl bg-card shadow-none",
                  fieldErrors.headline && "border-destructive"
                )}
                {...ariaInvalid(Boolean(fieldErrors.headline))}
              />
              {fieldErrors.headline && (
                <Text className="text-xs text-destructive">
                  {fieldErrors.headline}
                </Text>
              )}
            </View>

            {/* Skills */}
            <View className="gap-1.5">
              <Label nativeID="profile-skills-label">
                Skills ({selectedSkills.length}/10 selected)
              </Label>
              <View
                aria-labelledby="profile-skills-label"
                className="flex-row flex-wrap gap-1.5"
              >
                {SKILLS.map((skill) => {
                  const isSelected = selectedSkills.includes(skill);
                  return (
                    <Pressable
                      key={skill}
                      onPress={() => handleToggleSkill(skill)}
                      disabled={saving}
                      accessibilityRole="button"
                      accessibilityState={{
                        selected: isSelected,
                        disabled: saving,
                      }}
                      className={cn(
                        "min-h-11 flex-row items-center justify-center gap-1.5 px-3 rounded-full border",
                        isSelected
                          ? "bg-primary border-primary"
                          : "bg-card border-input active:bg-muted"
                      )}
                    >
                      {isSelected ? (
                        <Icon
                          name="check"
                          size={14}
                          color={colors.primaryForeground}
                        />
                      ) : null}
                      <Text
                        className={cn(
                          "text-xs font-medium",
                          isSelected
                            ? "text-primary-foreground"
                            : "text-foreground"
                        )}
                      >
                        {skill}
                      </Text>
                    </Pressable>
                  );
                })}
              </View>
              {fieldErrors.skills && (
                <Text className="text-xs text-destructive">
                  {fieldErrors.skills}
                </Text>
              )}
            </View>

            {/* Languages */}
            <View className="gap-1.5">
              <Label nativeID="profile-languages-label">
                Languages (comma-separated, 1 to 5)
              </Label>
              <Input
                aria-labelledby="profile-languages-label"
                value={languagesText}
                onChangeText={(val) => {
                  setLanguagesText(val);
                  clearFieldError("languages");
                }}
                placeholder="e.g. English, Japanese"
                editable={!saving}
                className={cn(
                  "h-12 sm:h-12 rounded-xl bg-card shadow-none",
                  fieldErrors.languages && "border-destructive"
                )}
                {...ariaInvalid(Boolean(fieldErrors.languages))}
              />
              {fieldErrors.languages && (
                <Text className="text-xs text-destructive">
                  {fieldErrors.languages}
                </Text>
              )}
            </View>

            {/* Bio */}
            <View className="gap-1.5">
              <View className="flex-row items-center justify-between gap-2">
                <Label nativeID="profile-bio-label">Bio (optional)</Label>
                <Text className="text-xs text-muted-foreground shrink-0">
                  {bio.length}/1000
                </Text>
              </View>
              <Textarea
                aria-labelledby="profile-bio-label"
                value={bio}
                onChangeText={(val) => {
                  setBio(val);
                  clearFieldError("bio");
                }}
                placeholder="Describe your experience, typical deliverables, and work style..."
                multiline
                numberOfLines={4}
                textAlignVertical="top"
                editable={!saving}
                className={cn(
                  "rounded-xl shadow-none min-h-[96px] bg-card",
                  fieldErrors.bio && "border-destructive"
                )}
                {...ariaInvalid(Boolean(fieldErrors.bio))}
              />
              {fieldErrors.bio && (
                <Text className="text-xs text-destructive">
                  {fieldErrors.bio}
                </Text>
              )}
            </View>
          </Card>

          <Card className="gap-4">
            <SectionTitle title="Work terms" />

            {/* Currency */}
            <View className="gap-1.5">
              <Label nativeID="profile-currency-label">Currency</Label>
              <View
                aria-labelledby="profile-currency-label"
                className="flex-row flex-wrap items-center gap-2"
              >
                {CURRENCIES.map((curr) => {
                  const active = currency === curr;
                  return (
                    <Pressable
                      key={curr}
                      onPress={() => {
                        setCurrency(curr);
                        clearFieldError("rateMin");
                        clearFieldError("rateMax");
                      }}
                      disabled={saving}
                      accessibilityRole="button"
                      accessibilityState={{
                        selected: active,
                        disabled: saving,
                      }}
                      className={cn(
                        "min-h-11 justify-center px-4 rounded-full border",
                        active
                          ? "bg-primary border-primary"
                          : "bg-card border-input active:bg-muted"
                      )}
                    >
                      <Text
                        className={cn(
                          "text-xs font-semibold",
                          active
                            ? "text-primary-foreground"
                            : "text-foreground"
                        )}
                      >
                        {curr}
                      </Text>
                    </Pressable>
                  );
                })}
              </View>
            </View>

            {/* Rate min and rate max */}
            <View className="gap-1.5">
              <View className="flex-col sm:flex-row gap-3">
                <View className="w-full sm:flex-1 min-w-0 gap-1.5">
                  <Label nativeID="profile-rate-min-label">
                    Rate min ({rateUnitHint})
                  </Label>
                  <Input
                    aria-labelledby="profile-rate-min-label"
                    value={rateMinText}
                    onChangeText={(val) => {
                      setRateMinText(val);
                      clearFieldError("rateMin");
                    }}
                    placeholder={currency === "INR" ? "e.g. 1500" : "e.g. 3000"}
                    keyboardType="numeric"
                    editable={!saving}
                    className={cn(
                      "h-12 sm:h-12 rounded-xl bg-card shadow-none",
                      fieldErrors.rateMin && "border-destructive"
                    )}
                    {...ariaInvalid(Boolean(fieldErrors.rateMin))}
                  />
                  {fieldErrors.rateMin && (
                    <Text className="text-xs text-destructive">
                      {fieldErrors.rateMin}
                    </Text>
                  )}
                </View>

                <View className="w-full sm:flex-1 min-w-0 gap-1.5">
                  <Label nativeID="profile-rate-max-label">
                    Rate max ({rateUnitHint})
                  </Label>
                  <Input
                    aria-labelledby="profile-rate-max-label"
                    value={rateMaxText}
                    onChangeText={(val) => {
                      setRateMaxText(val);
                      clearFieldError("rateMax");
                    }}
                    placeholder={currency === "INR" ? "e.g. 3000" : "e.g. 6000"}
                    keyboardType="numeric"
                    editable={!saving}
                    className={cn(
                      "h-12 sm:h-12 rounded-xl bg-card shadow-none",
                      fieldErrors.rateMax && "border-destructive"
                    )}
                    {...ariaInvalid(Boolean(fieldErrors.rateMax))}
                  />
                  {fieldErrors.rateMax && (
                    <Text className="text-xs text-destructive">
                      {fieldErrors.rateMax}
                    </Text>
                  )}
                </View>
              </View>

              {rateMinPreview !== null &&
                rateMinPreview > 0 &&
                rateMaxPreview !== null &&
                rateMaxPreview > 0 && (
                  <Text
                    className="text-xs text-muted-foreground"
                    style={{ fontVariant: ["tabular-nums"] }}
                  >
                    Range: {formatMoney(rateMinPreview, currency)} –{" "}
                    {formatMoney(rateMaxPreview, currency)}
                  </Text>
                )}
            </View>

            {/* Available from & Hours per week */}
            <View className="flex-col sm:flex-row gap-3">
              <View className="w-full sm:flex-1 min-w-0 gap-1.5">
                <Label nativeID="profile-available-from-label">
                  Available from (YYYY-MM-DD)
                </Label>
                <Input
                  aria-labelledby="profile-available-from-label"
                  value={availableFrom}
                  onChangeText={(val) => {
                    setAvailableFrom(val);
                    clearFieldError("availableFrom");
                  }}
                  placeholder="2026-12-15"
                  editable={!saving}
                  className={cn(
                    "h-12 sm:h-12 rounded-xl bg-card shadow-none",
                    fieldErrors.availableFrom && "border-destructive"
                  )}
                  {...ariaInvalid(Boolean(fieldErrors.availableFrom))}
                />
                {fieldErrors.availableFrom && (
                  <Text className="text-xs text-destructive">
                    {fieldErrors.availableFrom}
                  </Text>
                )}
              </View>

              <View className="w-full sm:flex-1 min-w-0 gap-1.5">
                <Label nativeID="profile-hours-per-week-label">
                  Hours per week (1–60)
                </Label>
                <Input
                  aria-labelledby="profile-hours-per-week-label"
                  value={hoursPerWeekText}
                  onChangeText={(val) => {
                    setHoursPerWeekText(val);
                    clearFieldError("hoursPerWeek");
                  }}
                  placeholder="e.g. 25"
                  keyboardType="numeric"
                  editable={!saving}
                  className={cn(
                    "h-12 sm:h-12 rounded-xl bg-card shadow-none",
                    fieldErrors.hoursPerWeek && "border-destructive"
                  )}
                  {...ariaInvalid(Boolean(fieldErrors.hoursPerWeek))}
                />
                {fieldErrors.hoursPerWeek && (
                  <Text className="text-xs text-destructive">
                    {fieldErrors.hoursPerWeek}
                  </Text>
                )}
              </View>
            </View>

            {/* Open to rescue invites */}
            <View className="flex-row items-center justify-between gap-3 min-h-11 border-t border-border pt-3">
              <View className="flex-1 min-w-0">
                <Label
                  nativeID="profile-open-to-rescue-label"
                  disabled={saving}
                  onPress={() => {
                    if (!saving) {
                      setOpenToRescue((prev) => !prev);
                    }
                  }}
                >
                  Open to rescue invites
                </Label>
              </View>
              <View className="flex-row items-center gap-2.5 shrink-0">
                <Text className="text-sm font-medium text-muted-foreground">
                  {openToRescue ? "Yes" : "No"}
                </Text>
                <Switch
                  aria-labelledby="profile-open-to-rescue-label"
                  checked={openToRescue}
                  onCheckedChange={setOpenToRescue}
                  disabled={saving}
                  hitSlop={12}
                />
              </View>
            </View>
          </Card>

          {saving && (
            <View className="bg-accent rounded-xl p-3.5 flex-row items-center gap-3">
              <ActivityIndicator size="small" color={colors.primary} />
              <Text className="text-sm font-medium text-accent-foreground flex-1 min-w-0">
                Saving… the local AI updates your matching profile (up to 30
                seconds).
              </Text>
            </View>
          )}

          {savedAt && (
            <View className="bg-success-soft rounded-xl p-3.5 flex-row items-center gap-2">
              <Icon name="check" size={16} color={colors.success} />
              <Text className="text-sm font-semibold text-success flex-1 min-w-0">
                Saved · Updated {formatDate(savedAt)}
              </Text>
            </View>
          )}

          {saveError && (
            <ErrorBox message={saveError}>
              {saveNeedsVerify ? (
                <View className="flex-row">
                  <Button
                    variant="secondary"
                    onPress={() => router.push("/inbox")}
                    title="Open demo inbox"
                  />
                </View>
              ) : null}
            </ErrorBox>
          )}

          <Button
            variant="primary"
            icon="check"
            onPress={handleSave}
            loading={saving}
            disabled={saving}
            title="Save profile"
            className="w-full sm:w-auto sm:self-start"
          />
        </View>
      )}
    </Screen>
  );
}
