from datetime import date

import pytest

from app.notices import (
    MAX_TEXT_LENGTH,
    Notice,
    NoticeKind,
    build_notice,
    classify_notice,
    most_urgent,
)
from app.notices.constants import CAUSE_PATTERN
from app.regions import Region
from tests.support.constants import TODAY, TOMORROW


class TestNetworkLimits:
    def test_network_restrictions_beside_the_schedule_are_their_own_kind(self) -> None:
        text = (
            "На 17.11.2026 буде застосовано ГПВ. У зв'язку з наслідками атак "
            "в області крім ГПВ діють мережеві обмеження."
        )

        assert classify_notice(text) == [
            NoticeKind.NETWORK_LIMITS,
            NoticeKind.SCHEDULED,
        ]

    def test_it_is_less_urgent_than_an_accident_and_more_than_planned_works(
        self,
    ) -> None:
        kinds = list(NoticeKind)

        assert kinds.index(NoticeKind.ACCIDENT) < kinds.index(NoticeKind.NETWORK_LIMITS)
        assert kinds.index(NoticeKind.NETWORK_LIMITS) < kinds.index(
            NoticeKind.PLANNED_WORKS
        )


class TestIndustryLimits:
    @pytest.mark.parametrize(
        "text",
        [
            "17.11 для промисловості діятимуть графіки обмеження потужності (ГОП)",
            "Діє ГОП у повному обсязі",
            "Графіки обмеження споживання електричної потужності",
        ],
        ids=["power", "abbreviation", "consumption"],
    )
    def test_power_limits_are_a_scheduled_regime(self, text: str) -> None:
        assert classify_notice(text) == [NoticeKind.SCHEDULED]


class TestMostUrgent:
    def notice(self, *kinds: NoticeKind) -> Notice:
        return Notice(region=Region.KYIV, kinds=list(kinds), text="Текст.")

    def test_the_most_urgent_kind_wins(self) -> None:
        scheduled = self.notice(NoticeKind.SCHEDULED)
        accident = self.notice(NoticeKind.ACCIDENT, NoticeKind.SCHEDULED)

        assert most_urgent([scheduled, accident]) is accident

    def test_of_equally_urgent_ones_the_first_wins(self) -> None:
        first, second = (
            self.notice(NoticeKind.SCHEDULED),
            self.notice(NoticeKind.SCHEDULED),
        )

        assert most_urgent([first, second]) is first

    def test_no_notices_is_none(self) -> None:
        assert most_urgent([]) is None


class TestScheduleNegation:
    @pytest.mark.parametrize(
        "text",
        [
            "Діють аварійні відключення. Графіки погодинних відключень не діють.",
            "Діють аварійні відключення, графіки погодинних відключень не діють",
            "Діють аварійні відключення. Графіки стабілізаційних відключень скасовано.",
        ],
        ids=["sentence", "clause", "cancelled"],
    )
    def test_a_schedule_that_is_said_not_to_apply_is_not_scheduled(
        self, text: str
    ) -> None:
        assert classify_notice(text) == [NoticeKind.ACCIDENT]

    def test_a_schedule_in_another_sentence_than_the_negation_stays_scheduled(
        self,
    ) -> None:
        text = (
            "Діють екстрені відключення в частині області. "
            "В решті області діють графіки погодинних відключень."
        )

        assert classify_notice(text) == [NoticeKind.EMERGENCY, NoticeKind.SCHEDULED]


class TestClassifyNotice:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            pytest.param(
                "Діють екстрені відключення", NoticeKind.EMERGENCY, id="emergency"
            ),
            pytest.param("Є аварійні відключення", NoticeKind.ACCIDENT, id="accident"),
            pytest.param(
                "На Сумщині введені графіки аварійних відключень",
                NoticeKind.ACCIDENT,
                id="accident-schedules-genitive",
            ),
            pytest.param(
                "Повідомляємо про аварійне знеструмлення",
                NoticeKind.ACCIDENT,
                id="accident-blackout",
            ),
            pytest.param(
                "Запроваджено ГАВ та СГАВ", NoticeKind.ACCIDENT, id="gav-abbreviation"
            ),
            pytest.param(
                "Заплановані планові відключення",
                NoticeKind.PLANNED_WORKS,
                id="planned",
            ),
            pytest.param(
                "Ремонтні роботи на лінії", NoticeKind.PLANNED_WORKS, id="repair-works"
            ),
            pytest.param(
                "Ремонтними роботами займається бригада",
                NoticeKind.PLANNED_WORKS,
                id="works-in-any-case",
            ),
            pytest.param(
                "Діють стабілізаційні відключення",
                NoticeKind.SCHEDULED,
                id="stabilisation",
            ),
            pytest.param("Застосовано ГПВ", NoticeKind.SCHEDULED, id="gpv"),
            pytest.param(
                "Діють графіки погодинних відключень",
                NoticeKind.SCHEDULED,
                id="hourly-schedules",
            ),
            pytest.param(
                "Застосовано 3 і 4 черги", NoticeKind.SCHEDULED, id="queues-applied"
            ),
            pytest.param(
                "ЕКСТРЕНІ ВІДКЛЮЧЕННЯ", NoticeKind.EMERGENCY, id="ignores-case"
            ),
        ],
    )
    def test_a_single_kind_is_recognised(self, text: str, expected: NoticeKind) -> None:
        assert classify_notice(text) == [expected]

    def test_several_kinds_come_most_urgent_first(self) -> None:
        text = (
            "Для решти області стабілізаційні відключення, "
            "для Дніпра екстрені відключення."
        )

        assert classify_notice(text) == [NoticeKind.EMERGENCY, NoticeKind.SCHEDULED]

    def test_all_kinds_together_are_ordered_by_urgency(self) -> None:
        text = (
            "стабілізаційні відключення, планові відключення, "
            "аварійні відключення, екстрені відключення"
        )

        assert classify_notice(text) == [
            NoticeKind.EMERGENCY,
            NoticeKind.ACCIDENT,
            NoticeKind.PLANNED_WORKS,
            NoticeKind.SCHEDULED,
        ]

    @pytest.mark.parametrize(
        "text",
        [
            pytest.param(
                "Щоб уникнути екстрених відключень, заощаджуйте світло",
                id="emergency-advice",
            ),
            pytest.param(
                "Аби не було аварійних відключень, не вмикайте обігрівачі",
                id="accident-advice",
            ),
            pytest.param(
                "Через стабілізаційних відключень немає потреби",
                id="scheduled-genitive",
            ),
            pytest.param("Дякуємо за розуміння", id="unrelated"),
            pytest.param("ГПВшний", id="gpv-inside-a-word"),
            pytest.param("", id="empty"),
        ],
    )
    def test_advice_and_unrelated_text_is_other(self, text: str) -> None:
        assert classify_notice(text) == [NoticeKind.OTHER]


class TestBuildNotice:
    @pytest.mark.parametrize("text", ["", "   ", "\n\t "])
    def test_empty_text_is_no_notice(self, text: str) -> None:
        assert build_notice(Region.KYIV, text, TODAY) is None

    def test_whitespace_is_collapsed(self) -> None:
        notice = build_notice(
            Region.KYIV, "  Діють\n  стабілізаційні   відключення. ", TODAY
        )

        assert notice is not None
        assert notice.text == "Діють стабілізаційні відключення."

    def test_the_notice_is_classified(self) -> None:
        notice = build_notice(Region.LVIV, "Діють екстрені відключення", TODAY)

        assert notice is not None
        assert (notice.region, notice.kinds) == (Region.LVIV, [NoticeKind.EMERGENCY])

    def test_too_long_text_is_cut_to_the_limit(self) -> None:
        notice = build_notice(Region.KYIV, "а" * (MAX_TEXT_LENGTH + 500), TODAY)

        assert notice is not None
        assert len(notice.text) == MAX_TEXT_LENGTH

    def test_text_at_the_limit_is_kept_whole(self) -> None:
        notice = build_notice(Region.KYIV, "а" * MAX_TEXT_LENGTH, TODAY)

        assert notice is not None
        assert len(notice.text) == MAX_TEXT_LENGTH

    def test_the_day_is_taken_from_the_text(self) -> None:
        notice = build_notice(Region.KYIV, "Відключення на 17.11.2026", TODAY)

        assert notice is not None
        assert notice.applies_on == TOMORROW

    def test_text_without_a_day_applies_on_nothing(self) -> None:
        notice = build_notice(Region.KYIV, "Діють відключення", TODAY)

        assert notice is not None
        assert notice.applies_on is None


class TestCauseIsNotAnnounced:
    @pytest.mark.parametrize(
        "text",
        [
            pytest.param(
                "Уночі внаслідок ворожої атаки пошкоджено об'єкти енергетичної "
                "інфраструктури.",
                id="attack-damage",
            ),
            pytest.param(
                "Роботи з відновлення електропостачання для споживачів тривають",
                id="restoration-works",
            ),
            pytest.param(
                "Енергетики другу добу працюють, щоб усунути наслідки аварії",
                id="aftermath",
            ),
            pytest.param(
                "Через обстріли без світла лишилися 5 тис. родин", id="shelling"
            ),
            pytest.param(
                "Ракетні удари по енергетиці, прильоти в районі", id="missiles"
            ),
            pytest.param("Збито шахедів, уламки дронів пошкодили лінію", id="drones"),
            pytest.param(
                "Складність пошкодження не дозволяє відновити живлення", id="damage"
            ),
            pytest.param("Триває заживлення споживачів", id="reconnection"),
        ],
    )
    def test_text_with_nothing_but_a_cause_is_no_notice(self, text: str) -> None:
        assert build_notice(Region.SUMY, text, TODAY) is None

    @pytest.mark.parametrize(
        ("text", "kind"),
        [
            pytest.param(
                "Через постійні ворожі обстріли та наслідки ракетно-дронових атак за "
                "розпорядженням НЕК «Укренерго» запроваджено графіки погодинних "
                "відключень",
                NoticeKind.SCHEDULED,
                id="cherkasy-intro",
            ),
            pytest.param(
                "Причина - пошкодження енергосистеми внаслідок систематичних атак "
                "армії рф. На Сумщині введені графіки аварійних відключень для 1-5 "
                "черг",
                NoticeKind.ACCIDENT,
                id="sumy-gav",
            ),
            pytest.param(
                "Внаслідок складної ситуації в енергосистемі вимушено запроваджені "
                "графіки погодинних відключень",
                NoticeKind.SCHEDULED,
                id="vinnytsia-banner",
            ),
            pytest.param(
                "Через ворожі обстріли ГПВ застосовано до 1-5 черг",
                NoticeKind.SCHEDULED,
                id="gpv-queues",
            ),
        ],
    )
    def test_regime_naming_its_cause_keeps_the_kind_and_drops_the_cause(
        self, text: str, kind: NoticeKind
    ) -> None:
        notice = build_notice(Region.CHERKASY, text, TODAY)

        assert notice is not None
        assert notice.kinds == [kind]
        assert notice.text
        assert not CAUSE_PATTERN.search(notice.text.lower())

    def test_an_inserted_clause_with_the_cause_is_cut_out(self) -> None:
        text = (
            "За вказівкою НЕК у зв'язку зі складною ситуацією, яка склалася через "
            "ворожі обстріли, у понеділок діятимуть графіки відключень (ГПВ)."
        )

        notice = build_notice(Region.KHARKIV, text, TODAY)

        assert notice is not None
        assert notice.text == (
            "За вказівкою НЕК у зв'язку зі складною ситуацією, у понеділок діятимуть "
            "графіки відключень (ГПВ)."
        )

    def test_the_sentence_with_the_cause_is_dropped_but_still_sets_the_kind(
        self,
    ) -> None:
        text = (
            "Діють ГПВ за графіком. У зв'язку з наслідками атак на інфраструктуру "
            "в області діють мережеві обмеження."
        )

        notice = build_notice(Region.ZHYTOMYR, text, TODAY)

        assert notice is not None
        assert notice.kinds == [NoticeKind.NETWORK_LIMITS, NoticeKind.SCHEDULED]
        assert notice.text == "Діють ГПВ за графіком."

    def test_a_text_that_was_only_the_cause_gets_the_wording_of_its_kind(self) -> None:
        notice = build_notice(
            Region.CHERKASY, "Через ворожі обстріли застосовано ГПВ до 1-5 черг", TODAY
        )

        assert notice is not None
        assert notice.text == "Діють стабілізаційні відключення за графіком."

    def test_text_without_cause_words_and_without_kind_is_still_a_notice(self) -> None:
        notice = build_notice(Region.KYIV, "Діють відключення", TODAY)

        assert notice is not None
        assert notice.kinds == [NoticeKind.OTHER]


class TestNoticeDayFollowsTheGivenDay:
    @pytest.mark.parametrize(
        ("text", "current", "expected"),
        [
            pytest.param("Відключення 16.11", TODAY, TODAY, id="date-without-year"),
            pytest.param(
                "Відключення 16.11",
                date(2027, 11, 15),
                date(2027, 11, 16),
                id="same-date-another-year",
            ),
            pytest.param(
                "Відключення 02.01",
                date(2026, 12, 30),
                date(2027, 1, 2),
                id="next-year",
            ),
            pytest.param(
                "Відключення 30.12",
                date(2027, 1, 1),
                date(2026, 12, 30),
                id="prev-year",
            ),
            pytest.param("Відключення сьогодні", TODAY, TODAY, id="today"),
            pytest.param("Відключення завтра", TODAY, TOMORROW, id="tomorrow"),
            pytest.param(
                "Відключення завтра",
                date(2026, 12, 31),
                date(2027, 1, 1),
                id="tomorrow-over-new-year",
            ),
            pytest.param(
                "Відключення сьогодні", TOMORROW, TOMORROW, id="today-a-day-later"
            ),
        ],
    )
    def test_the_day_is_counted_from_the_given_current_day(
        self, text: str, current: date, expected: date
    ) -> None:
        notice = build_notice(Region.KYIV, text, current)

        assert notice is not None
        assert notice.applies_on == expected

    def test_an_explicit_year_does_not_depend_on_the_current_day(self) -> None:
        notice = build_notice(
            Region.KYIV, "Відключення на 17.11.2026", date(2030, 1, 1)
        )

        assert notice is not None
        assert notice.applies_on == TOMORROW
