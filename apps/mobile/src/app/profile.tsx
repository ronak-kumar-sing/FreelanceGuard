import React, { useCallback, useState } from "react";
import {
  ActivityIndicator,
  Pressable,
  Text,
  TextInput,
  View,
} from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import {
  Badge,
  Button,
  Card,
  ErrorBox,
  H1,
  H2,
  Loading,
  Muted,
  Screen,
  StatTile,
} from "../components/ui";
import { useSession } from "../lib/session";
import { api, ApiError } from "../lib/api";
import { Currency, ProfileIn, ProfileOut } from "../lib/types";
import {
  formatDate,
  formatMoney,
  fromMinorUnits,
  toMinorUnits,
} from "../lib/format";
import { SKILLS } from "../lib/skills";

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
        <H1>My profile</H1>
        <View className="flex-row flex-wrap items-center gap-2">
          <Button
            variant="secondary"
            onPress={() => fetchProfile(true)}
            loading={refreshing}
            disabled={refreshing || saving}
            title="Refresh"
          />
          <Button
            variant="secondary"
            onPress={() => router.push("/")}
            title="Deals"
          />
        </View>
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
              <View className="flex-row items-center justify-between flex-wrap gap-2">
                <H2>Trust</H2>
                {profile.trust.status === "new" && (
                  <Badge status="new" label="New freelancer" />
                )}
              </View>

              {profile.trust.status === "new" && (
                <Text className="text-sm text-slate-600">
                  Fewer than two completed milestones, so no score yet.
                </Text>
              )}

              <View className="flex-row flex-wrap gap-3 pt-2 border-t border-slate-100">
                <StatTile
                  label="Completed milestones"
                  value={profile.trust.completed_milestones}
                  icon="check"
                  tone="emerald"
                  className="flex-1 min-w-[135px]"
                />
                <StatTile
                  label="On time"
                  value={
                    profile.trust.on_time_percent !== null
                      ? `${profile.trust.on_time_percent}%`
                      : "—"
                  }
                  icon="clock"
                  tone="indigo"
                  className="flex-1 min-w-[135px]"
                />
                <StatTile
                  label="Deals abandoned"
                  value={profile.trust.deals_abandoned}
                  icon="warning"
                  tone="rose"
                  className="flex-1 min-w-[135px]"
                />
              </View>
            </Card>
          )}

          <Card className="gap-4">
            <H2>
              {profile === null
                ? "Create your freelancer profile"
                : "Profile details"}
            </H2>

            {/* Headline */}
            <View>
              <View className="flex-row items-center justify-between mb-1">
                <Text className="text-xs font-semibold text-slate-700">
                  Headline
                </Text>
                <Text className="text-xs text-slate-500">
                  {headline.trim().length}/120
                </Text>
              </View>
              <TextInput
                value={headline}
                onChangeText={(val) => {
                  setHeadline(val);
                  clearFieldError("headline");
                }}
                placeholder="e.g. Full-stack React Native and FastAPI developer"
                editable={!saving}
                className="bg-white border border-slate-300 rounded-xl px-3 py-2.5 min-h-[44px] text-sm text-slate-900"
              />
              {fieldErrors.headline && (
                <Text className="text-xs text-rose-700 mt-1">
                  {fieldErrors.headline}
                </Text>
              )}
            </View>

            {/* Skills */}
            <View>
              <Text className="text-xs font-semibold text-slate-700 mb-1.5">
                Skills ({selectedSkills.length}/10 selected)
              </Text>
              <View className="flex-row flex-wrap gap-1.5">
                {SKILLS.map((skill) => {
                  const isSelected = selectedSkills.includes(skill);
                  return (
                    <Pressable
                      key={skill}
                      onPress={() => handleToggleSkill(skill)}
                      disabled={saving}
                      className={`px-2.5 py-1 rounded-full border ${
                        isSelected
                          ? "bg-indigo-600 border-indigo-600"
                          : "bg-white border-slate-300 active:bg-slate-100"
                      }`}
                    >
                      <Text
                        className={`text-xs font-medium ${
                          isSelected ? "text-white" : "text-slate-700"
                        }`}
                      >
                        {skill}
                      </Text>
                    </Pressable>
                  );
                })}
              </View>
              {fieldErrors.skills && (
                <Text className="text-xs text-rose-700 mt-1.5">
                  {fieldErrors.skills}
                </Text>
              )}
            </View>

            {/* Languages */}
            <View>
              <Text className="text-xs font-semibold text-slate-700 mb-1">
                Languages (comma-separated, 1 to 5)
              </Text>
              <TextInput
                value={languagesText}
                onChangeText={(val) => {
                  setLanguagesText(val);
                  clearFieldError("languages");
                }}
                placeholder="e.g. English, Japanese"
                editable={!saving}
                className="bg-white border border-slate-300 rounded-xl px-3 py-2.5 min-h-[44px] text-sm text-slate-900"
              />
              {fieldErrors.languages && (
                <Text className="text-xs text-rose-700 mt-1">
                  {fieldErrors.languages}
                </Text>
              )}
            </View>

            {/* Currency */}
            <View>
              <Text className="text-xs font-semibold text-slate-700 mb-1.5">
                Currency
              </Text>
              <View className="flex-row flex-wrap items-center gap-2">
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
                      className={`px-3.5 py-1.5 rounded-full border ${
                        active
                          ? "bg-indigo-600 border-indigo-600"
                          : "bg-white border-slate-300 active:bg-slate-100"
                      }`}
                    >
                      <Text
                        className={`text-xs font-semibold ${
                          active ? "text-white" : "text-slate-700"
                        }`}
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
                <View className="w-full sm:flex-1 min-w-0">
                  <Text className="text-xs font-semibold text-slate-700 mb-1">
                    Rate min ({rateUnitHint})
                  </Text>
                  <TextInput
                    value={rateMinText}
                    onChangeText={(val) => {
                      setRateMinText(val);
                      clearFieldError("rateMin");
                    }}
                    placeholder={currency === "INR" ? "e.g. 1500" : "e.g. 3000"}
                    keyboardType="numeric"
                    editable={!saving}
                    className="bg-white border border-slate-300 rounded-xl px-3 py-2.5 min-h-[44px] text-sm text-slate-900"
                  />
                  {fieldErrors.rateMin && (
                    <Text className="text-xs text-rose-700 mt-1">
                      {fieldErrors.rateMin}
                    </Text>
                  )}
                </View>

                <View className="w-full sm:flex-1 min-w-0">
                  <Text className="text-xs font-semibold text-slate-700 mb-1">
                    Rate max ({rateUnitHint})
                  </Text>
                  <TextInput
                    value={rateMaxText}
                    onChangeText={(val) => {
                      setRateMaxText(val);
                      clearFieldError("rateMax");
                    }}
                    placeholder={currency === "INR" ? "e.g. 3000" : "e.g. 6000"}
                    keyboardType="numeric"
                    editable={!saving}
                    className="bg-white border border-slate-300 rounded-xl px-3 py-2.5 min-h-[44px] text-sm text-slate-900"
                  />
                  {fieldErrors.rateMax && (
                    <Text className="text-xs text-rose-700 mt-1">
                      {fieldErrors.rateMax}
                    </Text>
                  )}
                </View>
              </View>

              {rateMinPreview !== null &&
                rateMinPreview > 0 &&
                rateMaxPreview !== null &&
                rateMaxPreview > 0 && (
                  <Muted className="text-xs">
                    Range: {formatMoney(rateMinPreview, currency)} –{" "}
                    {formatMoney(rateMaxPreview, currency)}
                  </Muted>
                )}
            </View>

            {/* Available from & Hours per week */}
            <View className="flex-col sm:flex-row gap-3">
              <View className="w-full sm:flex-1 min-w-0">
                <Text className="text-xs font-semibold text-slate-700 mb-1">
                  Available from (YYYY-MM-DD)
                </Text>
                <TextInput
                  value={availableFrom}
                  onChangeText={(val) => {
                    setAvailableFrom(val);
                    clearFieldError("availableFrom");
                  }}
                  placeholder="2026-12-15"
                  editable={!saving}
                  className="bg-white border border-slate-300 rounded-xl px-3 py-2.5 min-h-[44px] text-sm text-slate-900"
                />
                {fieldErrors.availableFrom && (
                  <Text className="text-xs text-rose-700 mt-1">
                    {fieldErrors.availableFrom}
                  </Text>
                )}
              </View>

              <View className="w-full sm:flex-1 min-w-0">
                <Text className="text-xs font-semibold text-slate-700 mb-1">
                  Hours per week (1–60)
                </Text>
                <TextInput
                  value={hoursPerWeekText}
                  onChangeText={(val) => {
                    setHoursPerWeekText(val);
                    clearFieldError("hoursPerWeek");
                  }}
                  placeholder="e.g. 25"
                  keyboardType="numeric"
                  editable={!saving}
                  className="bg-white border border-slate-300 rounded-xl px-3 py-2.5 min-h-[44px] text-sm text-slate-900"
                />
                {fieldErrors.hoursPerWeek && (
                  <Text className="text-xs text-rose-700 mt-1">
                    {fieldErrors.hoursPerWeek}
                  </Text>
                )}
              </View>
            </View>

            {/* Bio */}
            <View>
              <View className="flex-row items-center justify-between mb-1">
                <Text className="text-xs font-semibold text-slate-700">
                  Bio (optional)
                </Text>
                <Text className="text-xs text-slate-500">
                  {bio.length}/1000
                </Text>
              </View>
              <TextInput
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
                className="bg-white border border-slate-300 rounded-xl p-3 text-sm text-slate-900 min-h-[96px]"
              />
              {fieldErrors.bio && (
                <Text className="text-xs text-rose-700 mt-1">
                  {fieldErrors.bio}
                </Text>
              )}
            </View>

            {/* Open to rescue invites */}
            <View>
              <Text className="text-xs font-semibold text-slate-700 mb-1.5">
                Open to rescue invites
              </Text>
              <View className="flex-row flex-wrap items-center gap-2">
                <Pressable
                  onPress={() => setOpenToRescue(true)}
                  disabled={saving}
                  className={`px-3.5 py-1.5 rounded-full border ${
                    openToRescue
                      ? "bg-indigo-600 border-indigo-600"
                      : "bg-white border-slate-300 active:bg-slate-100"
                  }`}
                >
                  <Text
                    className={`text-xs font-semibold ${
                      openToRescue ? "text-white" : "text-slate-700"
                    }`}
                  >
                    Yes
                  </Text>
                </Pressable>
                <Pressable
                  onPress={() => setOpenToRescue(false)}
                  disabled={saving}
                  className={`px-3.5 py-1.5 rounded-full border ${
                    !openToRescue
                      ? "bg-indigo-600 border-indigo-600"
                      : "bg-white border-slate-300 active:bg-slate-100"
                  }`}
                >
                  <Text
                    className={`text-xs font-semibold ${
                      !openToRescue ? "text-white" : "text-slate-700"
                    }`}
                  >
                    No
                  </Text>
                </Pressable>
              </View>
            </View>

            {saving && (
              <View className="bg-indigo-50 border border-indigo-200 rounded-xl p-3.5 flex-row items-center gap-3">
                <ActivityIndicator size="small" color="#4f46e5" />
                <Text className="text-sm font-medium text-indigo-900 flex-1">
                  Saving… the local AI updates your matching profile (up to 30
                  seconds).
                </Text>
              </View>
            )}

            {savedAt && (
              <View className="bg-emerald-50 border border-emerald-200 rounded-xl p-3.5">
                <Text className="text-sm font-semibold text-emerald-800">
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
          </Card>
        </View>
      )}
    </Screen>
  );
}
