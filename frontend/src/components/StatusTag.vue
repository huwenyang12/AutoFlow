
<script setup>
import { computed } from 'vue'
import { statusMeta } from '../utils/inspection'

const props = defineProps({
  status: String
})

const meta = computed(() => statusMeta(props.status))
</script>

<template>
  <el-tag :type="meta.type" effect="light">
    {{ meta.label }}
  </el-tag>
</template>
