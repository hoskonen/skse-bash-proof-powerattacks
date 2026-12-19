// BashProofPowerAttacks - test build 5.
//
// Rule (same as the "Blade and Blunt - Bashing - Patch" ESP, which handles B&B's bash stagger spells):
//   a QUICK bash can't interrupt anyone who is power attacking; a POWER bash still can.
//
// 1. Wraps the engine call that turns a melee hit into vanilla stagger (the call site Poise / Poise NG hook).
//    When a quick bash hits someone (player or NPC) who is power attacking, the hit's vanilla stagger is set
//    to 0 before the engine applies it. This matters for shield bashes: B&B zeroes weapon stagger only.
//    The target is also marked for a short window in which its recoilStart / recoilLargeStart requests are
//    dropped: the engine makes anyone hit by a bash mid-attack recoil, which cancels the attack too.
//    Every bash on the player and every bash on a power attacker is logged, with the target's attack state.
// 2. Diagnostics: for a short window after a bash lands on the player, logs the player's animation events
//    (minus the per-frame "End" spam) and every magic effect applied to the player.

namespace
{
	using Clock = std::chrono::steady_clock;

	constexpr auto kWatchWindow = std::chrono::milliseconds(1500);

	std::atomic<Clock::rep> g_lastBashOnPlayer{ 0 };  // steady_clock ticks; 0 = never

	bool InWatchWindow()
	{
		const auto last = g_lastBashOnPlayer.load(std::memory_order_relaxed);
		return last != 0 && Clock::now() - Clock::time_point(Clock::duration(last)) < kWatchWindow;
	}

	long long MsSinceBash()
	{
		const auto last = Clock::time_point(Clock::duration(g_lastBashOnPlayer.load(std::memory_order_relaxed)));
		return std::chrono::duration_cast<std::chrono::milliseconds>(Clock::now() - last).count();
	}

	bool IsBash(const RE::HitData& a_hit)
	{
		return a_hit.flags.any(RE::HitData::Flag::kBash) || a_hit.skill == RE::ActorValue::kBlock;
	}

	const char* NameOf(const RE::TESForm* a_form)
	{
		const char* name = a_form ? a_form->GetName() : nullptr;
		return name && *name ? name : "<unnamed>";
	}

	// References need TESObjectREFR::GetName (the base form's name); TESForm::GetName is empty for them.
	const char* NameOf(const RE::TESObjectREFR* a_ref)
	{
		const char* name = a_ref ? a_ref->GetName() : nullptr;
		return name && *name ? name : "<unnamed>";
	}

	const char* AttackStateName(RE::ATTACK_STATE_ENUM a_state)
	{
		using S = RE::ATTACK_STATE_ENUM;
		switch (a_state) {
		case S::kNone: return "none";
		case S::kDraw: return "windup";
		case S::kSwing: return "swing";
		case S::kHit: return "hit";
		case S::kNextAttack: return "nextAttack";
		case S::kFollowThrough: return "followThrough";
		case S::kBash: return "bash";
		default: return "other";
		}
	}

	bool ContainsNoCase(std::string_view a_text, std::string_view a_word)
	{
		return std::ranges::search(a_text, a_word, [](char a, char b) {
			return std::tolower(static_cast<unsigned char>(a)) == std::tolower(static_cast<unsigned char>(b));
		}).begin() != a_text.end();
	}

	// ---------- recoil protection ----------
	// A quick bash that lands on a power attacker marks the target for a short window; recoil requests
	// for a marked actor are dropped (the engine's own bash->recoil interrupt, separate from stagger).
	constexpr auto kRecoilWindow = std::chrono::milliseconds(300);

	std::mutex                                       g_markLock;
	std::unordered_map<RE::FormID, Clock::time_point> g_recoilMarks;

	void MarkForRecoilBlock(RE::FormID a_id)
	{
		std::scoped_lock lock(g_markLock);
		g_recoilMarks[a_id] = Clock::now();
	}

	bool IsMarkedForRecoilBlock(RE::FormID a_id)
	{
		std::scoped_lock lock(g_markLock);
		const auto it = g_recoilMarks.find(a_id);
		if (it == g_recoilMarks.end()) {
			return false;
		}
		if (Clock::now() - it->second < kRecoilWindow) {
			return true;
		}
		g_recoilMarks.erase(it);
		return false;
	}

	bool IsRecoilRequest(std::string_view a_event)
	{
		return ContainsNoCase(a_event, "recoil") && ContainsNoCase(a_event, "start");
	}

	// ---------- hit -> vanilla stagger ----------
	struct ProcessHitStagger
	{
		static void thunk(RE::Actor* a_target, RE::HitData& a_hit)
		{
			if (a_target && IsBash(a_hit)) {
				auto       aggressor = a_hit.aggressor.get();
				const bool isPlayer = a_target->IsPlayerRef();
				const bool powerAttacking = a_target->IsPowerAttacking();
				const auto state = a_target->AsActorState()->GetAttackState();

				const bool powerBash = a_hit.flags.any(RE::HitData::Flag::kPowerAttack);

				// Every bash on the player, and every bash that lands on anyone who is power attacking.
				if (isPlayer || powerAttacking) {
					logs::info("{} by {} on {}: targetPowerAttacking={} targetAttackState={} ({}) stagger={:.3f}",
						powerBash ? "POWER BASH" : "bash", NameOf(aggressor.get()), isPlayer ? "PLAYER" : NameOf(a_target),
						powerAttacking, AttackStateName(state), std::to_underlying(state), a_hit.stagger);
				}

				// The feature: a quick bash can't interrupt a power attack, through vanilla stagger or recoil.
				if (powerAttacking && !powerBash) {
					if (a_hit.stagger > 0.0f) {
						logs::info("  -> quick bash on a power attacker: vanilla stagger {:.3f} cancelled", a_hit.stagger);
						a_hit.stagger = 0.0f;
					}
					MarkForRecoilBlock(a_target->GetFormID());
				}
				if (isPlayer) {
					g_lastBashOnPlayer.store(Clock::now().time_since_epoch().count(), std::memory_order_relaxed);
				}
			}
			func(a_target, a_hit);
		}

		static inline REL::Relocation<decltype(thunk)> func;
	};

	// ---------- animation graph requests: drop recoil for marked actors ----------
	// IAnimationGraphManagerHolder::NotifyAnimationGraph, hooked separately for NPCs and the player.
	template <int ID>
	struct NotifyGraph
	{
		static bool thunk(RE::IAnimationGraphManagerHolder* a_holder, const RE::BSFixedString& a_event)
		{
			const std::string_view ev = a_event.c_str() ? a_event.c_str() : "";
			if (IsRecoilRequest(ev)) {
				auto*      actor = static_cast<RE::Actor*>(a_holder);
				const bool marked = IsMarkedForRecoilBlock(actor->GetFormID());
				if (marked || actor->IsPlayerRef()) {
					logs::info("{} request on {}: powerAttacking={} quickBashMark={}{}", ev,
						actor->IsPlayerRef() ? "PLAYER" : NameOf(actor), actor->IsPowerAttacking(), marked,
						marked ? " -> BLOCKED" : "");
				}
				if (marked) {
					return false;
				}
			}
			return func(a_holder, a_event);
		}

		static inline REL::Relocation<decltype(thunk)> func;
	};

	// ---------- diagnostics: player animation events ----------
	struct PlayerAnimEvents
	{
		static RE::BSEventNotifyControl thunk(RE::BSTEventSink<RE::BSAnimationGraphEvent>* a_sink,
			RE::BSAnimationGraphEvent* a_event, RE::BSTEventSource<RE::BSAnimationGraphEvent>* a_source)
		{
			if (a_event && InWatchWindow()) {
				// Log every tag in the window (it's short); interrupts are marked so they stand out.
				const std::string_view tag = a_event->tag.c_str();
				if (tag == "End") {  // fires every frame from some behavior; pure noise here
					return func(a_sink, a_event, a_source);
				}
				const bool interrupt = ContainsNoCase(tag, "stagger") || ContainsNoCase(tag, "recoil") ||
				                       ContainsNoCase(tag, "interrupt");
				logs::info("  [{} ms after bash] player anim: {}{} {}", MsSinceBash(), interrupt ? "!!! " : "", tag,
					a_event->payload.empty() ? "" : a_event->payload.c_str());
			}
			return func(a_sink, a_event, a_source);
		}

		static inline REL::Relocation<decltype(thunk)> func;
	};

	// ---------- diagnostics: magic effects applied to the player ----------
	class MagicEffectApplySink : public RE::BSTEventSink<RE::TESMagicEffectApplyEvent>
	{
	public:
		static MagicEffectApplySink* GetSingleton()
		{
			static MagicEffectApplySink singleton;
			return std::addressof(singleton);
		}

		RE::BSEventNotifyControl ProcessEvent(const RE::TESMagicEffectApplyEvent* a_event,
			RE::BSTEventSource<RE::TESMagicEffectApplyEvent>*) override
		{
			if (a_event && a_event->target && a_event->target->IsPlayerRef() && InWatchWindow()) {
				const auto* effect = RE::TESForm::LookupByID<RE::EffectSetting>(a_event->magicEffect);
				const char* edid = effect ? effect->GetFormEditorID() : "";
				logs::info("  [{} ms after bash] effect on player: {:08X} {} '{}' from {}", MsSinceBash(),
					a_event->magicEffect, edid && *edid ? edid : "-", NameOf(effect), NameOf(a_event->caster.get()));
			}
			return RE::BSEventNotifyControl::kContinue;
		}
	};

	bool InstallHooks()
	{
		// 1.5.97: ID 37673 + 0x3C0, 1.6.x: ID 38627 + 0x4A8 (taken from Poise NG, doodlum/skyrim-poise).
		const REL::Relocation<std::uintptr_t> site{ RELOCATION_ID(37673, 38627), REL::Relocate(0x3C0, 0x4A8) };

		// Refuse to patch if the expected `call rel32` isn't there (e.g. a game version where the function changed).
		const auto opcode = *reinterpret_cast<const std::uint8_t*>(site.address());
		if (opcode != 0xE8) {
			logs::error("hook site {:X} has opcode {:02X}, expected E8 (call); hook NOT installed", site.offset(), opcode);
			return false;
		}

		auto& trampoline = SKSE::GetTrampoline();
		ProcessHitStagger::func = trampoline.write_call<5>(site.address(), ProcessHitStagger::thunk);
		logs::info("hit stagger hook installed at {:X}", site.offset());

		// IAnimationGraphManagerHolder vtables (index 3), NotifyAnimationGraph = vfunc 1.
		REL::Relocation<std::uintptr_t> npcGraphVtbl{ RE::VTABLE_Character[3] };
		NotifyGraph<0>::func = npcGraphVtbl.write_vfunc(0x1, NotifyGraph<0>::thunk);
		REL::Relocation<std::uintptr_t> playerGraphVtbl{ RE::VTABLE_PlayerCharacter[3] };
		NotifyGraph<1>::func = playerGraphVtbl.write_vfunc(0x1, NotifyGraph<1>::thunk);
		logs::info("recoil block installed (NPC + player animation graph requests)");

		// PlayerCharacter's BSTEventSink<BSAnimationGraphEvent> vtable, ProcessEvent (same approach as Blade and Blunt).
		REL::Relocation<std::uintptr_t> animVtbl{ RE::VTABLE_PlayerCharacter[2] };
		PlayerAnimEvents::func = animVtbl.write_vfunc(0x1, PlayerAnimEvents::thunk);
		logs::info("player animation event logging installed");
		return true;
	}

	void OnMessage(SKSE::MessagingInterface::Message* a_msg)
	{
		if (a_msg->type == SKSE::MessagingInterface::kDataLoaded) {
			if (auto* holder = RE::ScriptEventSourceHolder::GetSingleton()) {
				holder->AddEventSink<RE::TESMagicEffectApplyEvent>(MagicEffectApplySink::GetSingleton());
				logs::info("magic effect logging installed");
			}
		}
	}
}

SKSE_PLUGIN_LOAD(const SKSE::LoadInterface* a_skse)
{
	SKSE::Init(a_skse);

	const auto ver = REL::Module::get().version();
	logs::info("BashProofPowerAttacks test 5 loaded on Skyrim {}", ver.string("."));

	SKSE::AllocTrampoline(14);
	InstallHooks();
	SKSE::GetMessagingInterface()->RegisterListener(OnMessage);

	return true;
}
